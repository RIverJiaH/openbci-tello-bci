from __future__ import annotations

import argparse
import csv
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.io import loadmat


PROJECT_ROOT = Path(__file__).resolve().parent.parent
INPUT_DIR = PROJECT_ROOT / "data" / "raw_mat" / "S001-S010"
OUTPUT_DIR = PROJECT_ROOT / "data" / "openbci_playback_txt"
LOG_DIR = PROJECT_ROOT / "logs" / "offline_cca"

SAMPLE_RATE = 250
TRIAL_INTERVAL_SECONDS = 0.5

# Wearable SSVEP BCI Dataset channel order.
CHANNEL_NAMES = ["POz", "PO3", "PO4", "PO5", "PO6", "Oz", "O1", "O2"]
ELECTRODE_NAMES = {1: "dry", 2: "wet"}

# Target order in the dataset interface: 1,2,3,4,5,6,7,8,9,0,*,#.
TARGET_LABELS = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "*", "#"]
TARGET_FREQUENCIES = np.array(
    [9.25, 11.25, 13.25, 9.75, 11.75, 13.75, 10.25, 12.25, 14.25, 10.75, 12.75, 14.75]
)

CCA_HARMONICS = 3
RECOGNITION_START_SECONDS = 0.64
RECOGNITION_DURATION_SECONDS = 2.0


def load_ssvep_data(mat_path: Path) -> np.ndarray:
    mat_data = loadmat(mat_path)
    if "data" not in mat_data:
        raise KeyError(f"{mat_path.name} does not contain variable 'data'")

    eeg_data = mat_data["data"]
    if eeg_data.ndim not in {4, 5}:
        raise ValueError(f"{mat_path.name}: expected 4D or 5D data, got {eeg_data.shape}")

    return eeg_data


def iter_trials(eeg_data: np.ndarray):
    """Yield target_index, electrode_index, block_index, trial_eeg(samples x channels)."""
    if eeg_data.ndim == 5:
        n_channels, _, n_electrodes, n_blocks, n_targets = eeg_data.shape
        if n_channels != len(CHANNEL_NAMES):
            raise ValueError(f"Expected 8 channels, got {n_channels}")
        for target_idx in range(n_targets):
            for electrode_idx in range(n_electrodes):
                for block_idx in range(n_blocks):
                    trial_eeg = eeg_data[:, :, electrode_idx, block_idx, target_idx].T
                    yield target_idx, electrode_idx + 1, block_idx + 1, trial_eeg
        return

    # Compatibility path for common benchmark data: channels x samples x trials x targets.
    n_channels, _, n_trials, n_targets = eeg_data.shape
    if n_channels >= 64:
        selected_channels = [28, 30, 31, 32, 34, 35, 36, 37]
        eeg_data = eeg_data[selected_channels, :, :, :]
    for target_idx in range(n_targets):
        for trial_idx in range(n_trials):
            trial_eeg = eeg_data[:, :, trial_idx, target_idx].T
            yield target_idx, 0, trial_idx + 1, trial_eeg


def convert_mat_to_openbci(mat_path: Path, output_path: Path) -> dict[str, int | float | str]:
    eeg_data = load_ssvep_data(mat_path)
    n_sample_per_trial = eeg_data.shape[1]
    n_targets = eeg_data.shape[-1]
    interval_samples = int(TRIAL_INTERVAL_SECONDS * SAMPLE_RATE)

    all_eeg_segments = []
    all_marker_segments = []
    trial_count = 0

    for target_idx, _, _, trial_eeg in iter_trials(eeg_data):
        all_eeg_segments.append(trial_eeg)
        trial_count += 1

        trial_marker = np.zeros(n_sample_per_trial)
        trial_marker[0] = target_idx + 1
        all_marker_segments.append(trial_marker)

        if interval_samples > 0:
            all_eeg_segments.append(np.zeros((interval_samples, trial_eeg.shape[1])))
            all_marker_segments.append(np.zeros(interval_samples))

    full_eeg = np.vstack(all_eeg_segments)
    full_marker = np.concatenate(all_marker_segments)
    total_samples = full_eeg.shape[0]

    sample_index = np.arange(total_samples)
    accel_data = np.zeros((total_samples, 3))
    timestamp_seconds = np.arange(total_samples) / SAMPLE_RATE
    unix_base = 1_719_705_600.0
    unix_timestamp = unix_base + timestamp_seconds

    formatted_base = datetime(2026, 6, 30, 0, 0, 0)
    formatted_timestamp = [
        (formatted_base + timedelta(seconds=float(sec))).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        for sec in timestamp_seconds
    ]

    full_data = np.column_stack(
        [
            sample_index,
            full_eeg,
            accel_data,
            np.zeros((total_samples, 7)),
            np.zeros((total_samples, 3)),
            unix_timestamp,
            full_marker,
        ]
    )

    columns = [
        "Sample Index",
        "EXG Channel 0",
        "EXG Channel 1",
        "EXG Channel 2",
        "EXG Channel 3",
        "EXG Channel 4",
        "EXG Channel 5",
        "EXG Channel 6",
        "EXG Channel 7",
        "Accel Channel 0",
        "Accel Channel 1",
        "Accel Channel 2",
        "Other",
        "Other",
        "Other",
        "Other",
        "Other",
        "Other",
        "Other",
        "Analog Channel 0",
        "Analog Channel 1",
        "Analog Channel 2",
        "Timestamp",
        "Other",
        "Timestamp (Formatted)",
    ]

    header_lines = [
        "%OpenBCI Raw EEG Data",
        f"%Number of channels = {len(CHANNEL_NAMES)}",
        f"%Sample Rate = {SAMPLE_RATE} Hz",
        "%Board = OpenBCI_GUI$BoardCytonSerial",
    ]

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="", encoding="utf-8") as f:
        for line in header_lines:
            f.write(line + "\n")
        df = pd.DataFrame(full_data, columns=columns[:-1])
        df["Timestamp (Formatted)"] = formatted_timestamp
        df.to_csv(f, index=False)

    return {
        "file": mat_path.name,
        "samples": total_samples,
        "seconds": round(total_samples / SAMPLE_RATE, 3),
        "targets": n_targets,
        "trials": trial_count,
    }


def make_cca_reference(freq: float, n_samples: int) -> np.ndarray:
    t = np.arange(n_samples) / SAMPLE_RATE
    refs = []
    for harmonic in range(1, CCA_HARMONICS + 1):
        refs.append(np.sin(2 * np.pi * harmonic * freq * t))
        refs.append(np.cos(2 * np.pi * harmonic * freq * t))
    return np.column_stack(refs)


def cca_score(x: np.ndarray, y: np.ndarray) -> float:
    x = x - x.mean(axis=0, keepdims=True)
    y = y - y.mean(axis=0, keepdims=True)

    qx, _ = np.linalg.qr(x)
    qy, _ = np.linalg.qr(y)
    singular_values = np.linalg.svd(qx.T @ qy, compute_uv=False)
    return float(singular_values[0])


def recognize_trial_frequency(trial_eeg: np.ndarray) -> tuple[int, float, float]:
    n_samples = trial_eeg.shape[0]
    scores = []
    for freq in TARGET_FREQUENCIES:
        reference = make_cca_reference(float(freq), n_samples)
        scores.append(cca_score(trial_eeg, reference))

    predicted_idx = int(np.argmax(scores))
    return predicted_idx + 1, float(TARGET_FREQUENCIES[predicted_idx]), float(scores[predicted_idx])


def recognize_mat_file(mat_path: Path, log_path: Path) -> dict[str, int | float | str]:
    eeg_data = load_ssvep_data(mat_path)

    log_path.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    correct = 0
    total = 0
    start = int(RECOGNITION_START_SECONDS * SAMPLE_RATE)
    stop = start + int(RECOGNITION_DURATION_SECONDS * SAMPLE_RATE)

    for target_idx, electrode_idx, block_idx, trial_eeg in iter_trials(eeg_data):
        expected_idx = target_idx + 1
        expected_freq = float(TARGET_FREQUENCIES[target_idx])
        recognition_eeg = trial_eeg[start:stop, :]
        predicted_idx, predicted_freq, score = recognize_trial_frequency(recognition_eeg)
        is_match = predicted_idx == expected_idx
        correct += int(is_match)
        total += 1
        rows.append(
            {
                "file": mat_path.name,
                "target_index": expected_idx,
                "target_label": TARGET_LABELS[target_idx],
                "electrode_index": electrode_idx,
                "electrode_type": ELECTRODE_NAMES.get(electrode_idx, "unknown"),
                "block_index": block_idx,
                "expected_frequency_hz": expected_freq,
                "predicted_index": predicted_idx,
                "predicted_label": TARGET_LABELS[predicted_idx - 1],
                "predicted_frequency_hz": predicted_freq,
                "cca_score": round(score, 6),
                "match": is_match,
            }
        )

    with log_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    return {
        "file": mat_path.name,
        "trials": total,
        "correct": correct,
        "accuracy": round(correct / total, 4) if total else 0.0,
    }


def batch_convert(input_dir: Path, output_dir: Path) -> list[dict[str, int | float | str]]:
    mat_files = sorted(input_dir.glob("*.mat"))
    if not mat_files:
        raise FileNotFoundError(f"No .mat files found in {input_dir}")

    results = []
    print(f"Found {len(mat_files)} .mat files. Converting to OpenBCI playback TXT...")
    for mat_path in mat_files:
        output_path = output_dir / f"{mat_path.stem}_openbci.txt"
        result = convert_mat_to_openbci(mat_path, output_path)
        results.append(result)
        print(f"[converted] {mat_path.name} -> {output_path.name}")
    return results


def batch_recognize(input_dir: Path, log_dir: Path) -> list[dict[str, int | float | str]]:
    mat_files = sorted(input_dir.glob("*.mat"))
    if not mat_files:
        raise FileNotFoundError(f"No .mat files found in {input_dir}")

    results = []
    print(f"Found {len(mat_files)} .mat files. Running CCA frequency recognition...")
    for mat_path in mat_files:
        log_path = log_dir / f"{mat_path.stem}_cca_frequency_log.csv"
        result = recognize_mat_file(mat_path, log_path)
        results.append(result)
        print(
            f"[recognized] {mat_path.name}: "
            f"{result['correct']}/{result['trials']} accuracy={result['accuracy']}"
        )

    summary_path = log_dir / "cca_summary.csv"
    with summary_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["file", "trials", "correct", "accuracy"])
        writer.writeheader()
        writer.writerows(results)
    print(f"Summary log saved: {summary_path}")
    return results


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Convert SSVEP .mat files to OpenBCI playback TXT and run CCA frequency recognition."
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=INPUT_DIR,
        help="Folder containing .mat files. Default: project/data/raw_mat/S001-S010",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=OUTPUT_DIR,
        help="Folder for OpenBCI playback TXT files. Default: project/data/openbci_playback_txt",
    )
    parser.add_argument(
        "--logs",
        type=Path,
        default=LOG_DIR,
        help="Folder for recognition logs. Default: project/logs/offline_cca",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    input_dir = args.input.resolve()
    output_dir = args.output.resolve()
    log_dir = args.logs.resolve()

    print(f"Input dir: {input_dir}")
    print(f"OpenBCI playback output dir: {output_dir}")
    print(f"Recognition log dir: {log_dir}")
    batch_convert(input_dir, output_dir)
    batch_recognize(input_dir, log_dir)
    print("Done.")


if __name__ == "__main__":
    main()
