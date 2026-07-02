from __future__ import annotations

import argparse
import csv
import time
from collections import deque
from pathlib import Path

import numpy as np
from pylsl import StreamInlet, resolve_streams
from scipy.signal import butter, filtfilt, iirnotch


DEFAULT_FREQS = [8.0, 10.0, 12.0, 15.0]
DEFAULT_COMMANDS = ["forward_or_takeoff", "turn_left", "turn_right", "back_or_land"]
PROJECT_ROOT = Path(__file__).resolve().parent.parent


def parse_float_list(value: str) -> list[float]:
    return [float(item.strip()) for item in value.split(",") if item.strip()]


def parse_str_list(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


def find_lsl_stream(name: str | None, stream_type: str | None, timeout: float = 10.0):
    print("Searching for OpenBCI GUI LSL stream...")
    deadline = None if timeout <= 0 else time.time() + timeout
    while deadline is None or time.time() < deadline:
        streams = resolve_streams(wait_time=1.0)
        candidates = []
        for stream in streams:
            if name and stream.name() != name:
                continue
            if stream_type and stream.type() != stream_type:
                continue
            candidates.append(stream)

        if candidates:
            print("Found LSL streams:")
            for stream in candidates:
                print(
                    f"  name={stream.name()} type={stream.type()} "
                    f"channels={stream.channel_count()} sfreq={stream.nominal_srate()} "
                    f"format={stream.channel_format()} source_id={stream.source_id()}"
                )
            return candidates[0]

        print("No matching LSL stream yet. Waiting...")

    raise RuntimeError(
        "No LSL stream found. Start OpenBCI GUI session, open Networking Widget, "
        "choose LSL, Data Type=Time Series, then start streaming."
    )


def preprocess(eeg_data: np.ndarray, sfreq: float) -> np.ndarray:
    """
    Word chapter 5 pipeline: 50 Hz notch, then 6-30 Hz band-pass.
    eeg_data shape: channels x samples.
    """
    processed = np.zeros_like(eeg_data, dtype=float)
    b0, a0 = iirnotch(w0=50, Q=35, fs=sfreq)
    b, a = butter(N=4, Wn=[6, 30], btype="bandpass", fs=sfreq)

    for ch in range(eeg_data.shape[0]):
        sig = eeg_data[ch, :]
        sig = sig - np.mean(sig)
        sig = filtfilt(b0, a0, sig)
        sig = filtfilt(b, a, sig)
        processed[ch, :] = sig

    return processed


def make_cca_reference(freq: float, sfreq: float, n_samples: int, n_harmonics: int) -> np.ndarray:
    t = np.arange(n_samples) / sfreq
    refs = []
    for harmonic in range(1, n_harmonics + 1):
        refs.append(np.sin(2 * np.pi * harmonic * freq * t))
        refs.append(np.cos(2 * np.pi * harmonic * freq * t))
    return np.column_stack(refs)


def cca_score(eeg_data: np.ndarray, reference: np.ndarray) -> float:
    """
    CCA score using QR/SVD.
    eeg_data shape: channels x samples.
    reference shape: samples x reference_components.
    """
    x = eeg_data.T
    y = reference
    x = x - x.mean(axis=0, keepdims=True)
    y = y - y.mean(axis=0, keepdims=True)

    qx, _ = np.linalg.qr(x)
    qy, _ = np.linalg.qr(y)
    singular_values = np.linalg.svd(qx.T @ qy, compute_uv=False)
    return float(singular_values[0])


def classify_ssvep(
    eeg_data: np.ndarray,
    sfreq: float,
    freqs: list[float],
    n_harmonics: int,
) -> tuple[int, float, float, list[float]]:
    processed = preprocess(eeg_data, sfreq)
    scores = []
    for freq in freqs:
        reference = make_cca_reference(freq, sfreq, processed.shape[1], n_harmonics)
        scores.append(cca_score(processed, reference))

    idx = int(np.argmax(scores))
    return idx, freqs[idx], float(scores[idx]), scores


def run_receiver(args: argparse.Namespace) -> None:
    freqs = parse_float_list(args.freqs)
    commands = parse_str_list(args.commands)
    if len(commands) != len(freqs):
        raise ValueError("--commands count must match --freqs count")

    stream = find_lsl_stream(args.stream_name, args.stream_type, args.timeout)
    inlet = StreamInlet(stream, max_buflen=60)
    inlet.open_stream(timeout=5.0)

    channel_count = stream.channel_count()
    sfreq = float(stream.nominal_srate() or args.sfreq)
    if sfreq <= 0:
        sfreq = args.sfreq

    channels = list(range(min(args.channels, channel_count)))
    window_samples = int(args.window_sec * sfreq)
    step_samples = int(args.step_sec * sfreq)
    if window_samples < int(1.0 * sfreq):
        raise ValueError("Window is too short. Use at least 1 second.")

    buffer: deque[np.ndarray] = deque(maxlen=window_samples)
    sample_counter = 0
    last_classify_count = 0

    log_path = Path(args.log)
    log_path.parent.mkdir(parents=True, exist_ok=True)

    print("Receiver started.")
    print(f"Using sfreq={sfreq} Hz, channels={channels}, window={args.window_sec}s")
    print(f"Target freqs={freqs}")
    print(f"Log file={log_path}")
    print("Press Ctrl+C to stop.")

    with log_path.open("a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "time",
                "samples_seen",
                "predicted_frequency_hz",
                "command",
                "confidence",
                "all_scores",
            ],
        )
        if f.tell() == 0:
            writer.writeheader()

        while True:
            chunk, _ = inlet.pull_chunk(timeout=1.0, max_samples=max(1, int(sfreq)))
            if not chunk:
                print("Waiting for samples...")
                continue

            for sample in chunk:
                eeg_sample = np.array(sample, dtype=float)[channels]
                buffer.append(eeg_sample)
                sample_counter += 1

            if len(buffer) < window_samples:
                continue
            if sample_counter - last_classify_count < step_samples:
                continue

            last_classify_count = sample_counter
            eeg_window = np.array(buffer, dtype=float).T
            idx, freq, confidence, scores = classify_ssvep(
                eeg_window,
                sfreq,
                freqs,
                args.harmonics,
            )
            command = commands[idx]
            now = time.strftime("%Y-%m-%d %H:%M:%S")
            print(
                f"[{now}] freq={freq:.2f}Hz command={command} "
                f"confidence={confidence:.4f}"
            )
            writer.writerow(
                {
                    "time": now,
                    "samples_seen": sample_counter,
                    "predicted_frequency_hz": freq,
                    "command": command,
                    "confidence": round(confidence, 6),
                    "all_scores": ";".join(f"{score:.6f}" for score in scores),
                }
            )
            f.flush()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Receive OpenBCI GUI LSL time-series data and run SSVEP CCA recognition."
    )
    parser.add_argument("--stream-name", default=None, help="LSL stream name. Leave empty to use first match.")
    parser.add_argument("--stream-type", default=None, help="LSL stream type. Leave empty to use first match.")
    parser.add_argument("--sfreq", type=float, default=250.0, help="Fallback sample rate if LSL does not report one.")
    parser.add_argument("--channels", type=int, default=8, help="Number of leading EEG channels to use.")
    parser.add_argument("--window-sec", type=float, default=2.5, help="CCA analysis window length.")
    parser.add_argument("--step-sec", type=float, default=0.5, help="How often to classify.")
    parser.add_argument("--harmonics", type=int, default=2, help="Number of harmonics in CCA reference.")
    parser.add_argument("--freqs", default="8,10,12,15", help="Comma-separated SSVEP target frequencies.")
    parser.add_argument(
        "--commands",
        default="forward_or_takeoff,turn_left,turn_right,back_or_land",
        help="Comma-separated command labels matching --freqs.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=0.0,
        help="Seconds to wait for an LSL stream. Use 0 to wait forever.",
    )
    parser.add_argument(
        "--log",
        default=str(PROJECT_ROOT / "logs" / "gui_lsl" / "gui_lsl_cca_log.csv"),
        help="CSV log output path.",
    )
    return parser.parse_args()


if __name__ == "__main__":
    run_receiver(parse_args())
