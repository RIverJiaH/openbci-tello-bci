from __future__ import annotations

import argparse
import csv
import time
from pathlib import Path

from djitellopy import Tello


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_LOG = PROJECT_ROOT / "logs" / "gui_lsl" / "gui_lsl_cca_log_4freq.csv"


class DroneController:
    def __init__(self, ip: str, dry_run: bool, move_distance: int, rotate_angle: int):
        self.ip = ip
        self.dry_run = dry_run
        self.move_distance = move_distance
        self.rotate_angle = rotate_angle
        self.drone: Tello | None = None
        self.airborne = False

    def connect(self) -> None:
        if self.dry_run:
            print("[DRY-RUN] Tello connection skipped.")
            return

        self.drone = Tello(host=self.ip)
        self.drone.connect()
        battery = self.drone.get_battery()
        print(f"Tello connected: {self.ip}, battery={battery}%")
        if battery < 20:
            raise RuntimeError("Battery is below 20%. Charge before flight.")

    def execute(self, command: str) -> None:
        if self.dry_run:
            print(f"[DRY-RUN] Execute command: {command}")
            return

        if self.drone is None:
            raise RuntimeError("Drone is not connected.")

        if command == "forward_or_takeoff":
            if not self.airborne:
                self.drone.takeoff()
                self.airborne = True
                print("Executed: takeoff")
            else:
                self.drone.move_forward(self.move_distance)
                print(f"Executed: move_forward {self.move_distance}cm")
            return

        if command == "turn_left":
            if self.airborne:
                self.drone.rotate_counter_clockwise(self.rotate_angle)
                print(f"Executed: rotate_counter_clockwise {self.rotate_angle}deg")
            else:
                print("Ignored turn_left: drone is not airborne.")
            return

        if command == "turn_right":
            if self.airborne:
                self.drone.rotate_clockwise(self.rotate_angle)
                print(f"Executed: rotate_clockwise {self.rotate_angle}deg")
            else:
                print("Ignored turn_right: drone is not airborne.")
            return

        if command == "back_or_land":
            if self.airborne:
                self.drone.land()
                self.airborne = False
                print("Executed: land")
            else:
                print("Ignored back_or_land: drone is already landed.")
            return

        print(f"Ignored unknown command: {command}")

    def land_if_needed(self) -> None:
        if self.dry_run or self.drone is None:
            return
        if self.airborne:
            print("Landing before exit...")
            self.drone.land()
            self.airborne = False

    def emergency(self) -> None:
        if self.dry_run or self.drone is None:
            print("[DRY-RUN] Emergency stop requested.")
            return
        self.drone.emergency()
        self.airborne = False

    def close(self) -> None:
        if self.drone is not None:
            self.drone.end()


class StableCommandFilter:
    def __init__(self, threshold: float, required_repeats: int, cooldown: float):
        self.threshold = threshold
        self.required_repeats = required_repeats
        self.cooldown = cooldown
        self.last_seen_command: str | None = None
        self.repeat_count = 0
        self.last_execute_time = 0.0

    def update(self, command: str, confidence: float) -> tuple[bool, str]:
        if confidence < self.threshold:
            self.last_seen_command = None
            self.repeat_count = 0
            return False, f"confidence too low: {confidence:.4f} < {self.threshold:.4f}"

        if command == self.last_seen_command:
            self.repeat_count += 1
        else:
            self.last_seen_command = command
            self.repeat_count = 1

        if self.repeat_count < self.required_repeats:
            return False, f"waiting stable repeats: {self.repeat_count}/{self.required_repeats}"

        now = time.time()
        if now - self.last_execute_time < self.cooldown:
            return False, "cooldown"

        self.last_execute_time = now
        self.repeat_count = 0
        return True, "accepted"


def read_rows(log_path: Path) -> list[dict[str, str]]:
    if not log_path.exists():
        return []
    with log_path.open("r", newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def run(args: argparse.Namespace) -> None:
    log_path = Path(args.log)
    controller = DroneController(args.ip, args.dry_run, args.move_distance, args.rotate_angle)
    cmd_filter = StableCommandFilter(args.threshold, args.repeats, args.cooldown)
    processed = 0

    print(f"Watching BCI command log: {log_path}")
    print(
        f"Safety: threshold={args.threshold}, repeats={args.repeats}, "
        f"cooldown={args.cooldown}s, dry_run={args.dry_run}"
    )
    controller.connect()

    try:
        while True:
            rows = read_rows(log_path)
            if len(rows) <= processed:
                time.sleep(args.poll_interval)
                continue

            for row in rows[processed:]:
                processed += 1
                command = row.get("command", "").strip()
                confidence = float(row.get("confidence", "0") or 0)
                freq = row.get("predicted_frequency_hz", "")
                timestamp = row.get("time", "")

                accepted, reason = cmd_filter.update(command, confidence)
                print(
                    f"[{timestamp}] freq={freq} command={command} "
                    f"confidence={confidence:.4f} -> {reason}"
                )
                if accepted:
                    controller.execute(command)

            time.sleep(args.poll_interval)
    except KeyboardInterrupt:
        print("\nStopping BCI Tello bridge.")
        if args.land_on_exit:
            controller.land_if_needed()
    finally:
        controller.close()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Bridge 4-frequency BCI command log to Tello control with safety filtering."
    )
    parser.add_argument("--log", default=str(DEFAULT_LOG), help="4freq BCI command CSV log path.")
    parser.add_argument("--ip", default="192.168.10.1", help="Tello IP. Default is normal Tello Wi-Fi IP.")
    parser.add_argument("--threshold", type=float, default=0.45, help="Minimum CCA confidence to accept.")
    parser.add_argument("--repeats", type=int, default=3, help="Required consecutive same commands.")
    parser.add_argument("--cooldown", type=float, default=2.0, help="Seconds between executed commands.")
    parser.add_argument("--move-distance", type=int, default=30, help="Forward movement distance in cm.")
    parser.add_argument("--rotate-angle", type=int, default=30, help="Left/right rotation angle in degrees.")
    parser.add_argument("--poll-interval", type=float, default=0.2, help="CSV polling interval in seconds.")
    parser.add_argument("--dry-run", action="store_true", help="Print accepted commands without flying.")
    parser.add_argument("--land-on-exit", action="store_true", help="Land when Ctrl+C stops the bridge.")
    return parser.parse_args()


if __name__ == "__main__":
    run(parse_args())
