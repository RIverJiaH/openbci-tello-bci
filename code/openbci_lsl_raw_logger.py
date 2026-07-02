from __future__ import annotations

import argparse
import csv
import time
from pathlib import Path

from pylsl import StreamInlet, resolve_streams


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def find_lsl_stream(name: str | None, stream_type: str | None, timeout: float):
    print("Searching for OpenBCI GUI LSL stream...")
    deadline = None if timeout <= 0 else time.time() + timeout

    while deadline is None or time.time() < deadline:
        streams = resolve_streams(wait_time=1.0)
        matches = []
        for stream in streams:
            if name and stream.name() != name:
                continue
            if stream_type and stream.type() != stream_type:
                continue
            matches.append(stream)

        if matches:
            for stream in matches:
                print(
                    f"Found stream: name={stream.name()} type={stream.type()} "
                    f"channels={stream.channel_count()} sfreq={stream.nominal_srate()}"
                )
            return matches[0]

        print("No matching LSL stream yet. Waiting...")

    raise RuntimeError("No LSL stream found.")


def default_log_path() -> Path:
    stamp = time.strftime("%Y%m%d_%H%M%S")
    return PROJECT_ROOT / "logs" / "raw_eeg" / f"openbci_raw_eeg_{stamp}.csv"


def run(args: argparse.Namespace) -> None:
    stream = find_lsl_stream(args.stream_name, args.stream_type, args.timeout)
    inlet = StreamInlet(stream, max_buflen=60)
    inlet.open_stream(timeout=5.0)

    channel_count = stream.channel_count()
    sfreq = stream.nominal_srate()
    log_path = Path(args.log) if args.log else default_log_path()
    log_path.parent.mkdir(parents=True, exist_ok=True)

    channel_columns = [f"channel_{i + 1}" for i in range(channel_count)]
    fieldnames = ["local_time", "lsl_timestamp", "sample_index", *channel_columns]

    print(f"Raw EEG logger started. channels={channel_count}, sfreq={sfreq}")
    print(f"Log file: {log_path}")
    print("Press Ctrl+C to stop.")

    sample_index = 0
    with log_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()

        try:
            while True:
                chunk, timestamps = inlet.pull_chunk(timeout=1.0, max_samples=max(1, int(sfreq or 250)))
                if not chunk:
                    print("Waiting for samples...")
                    continue

                for sample, lsl_timestamp in zip(chunk, timestamps):
                    row = {
                        "local_time": time.strftime("%Y-%m-%d %H:%M:%S"),
                        "lsl_timestamp": f"{lsl_timestamp:.6f}",
                        "sample_index": sample_index,
                    }
                    for i, value in enumerate(sample):
                        row[f"channel_{i + 1}"] = value
                    writer.writerow(row)
                    sample_index += 1

                f.flush()
                print(f"Recorded samples: {sample_index}", end="\r")
        except KeyboardInterrupt:
            print(f"\nStopped. Total samples recorded: {sample_index}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Record raw OpenBCI GUI LSL EEG samples to CSV.")
    parser.add_argument("--stream-name", default="obci_eeg1", help="LSL stream name from OpenBCI GUI.")
    parser.add_argument("--stream-type", default="EEG", help="LSL stream type from OpenBCI GUI.")
    parser.add_argument("--timeout", type=float, default=0.0, help="Seconds to wait. Use 0 to wait forever.")
    parser.add_argument("--log", default=None, help="Output CSV path. Default: logs/raw_eeg/openbci_raw_eeg_*.csv")
    return parser.parse_args()


if __name__ == "__main__":
    run(parse_args())
