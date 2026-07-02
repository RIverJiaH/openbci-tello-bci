from __future__ import annotations

import argparse
import sys
import time
from typing import Callable

from djitellopy import Tello, TelloSwarm


DEFAULT_SINGLE_IP = "192.168.10.1"
DEFAULT_SWARM_IPS = ["192.168.10.101", "192.168.10.102", "192.168.10.103"]


def parse_ips(value: str) -> list[str]:
    ips = [item.strip() for item in value.split(",") if item.strip()]
    if not ips:
        raise argparse.ArgumentTypeError("At least one IP is required")
    return ips


def confirm(action: str, yes: bool) -> None:
    if yes:
        return
    answer = input(f"Confirm action '{action}'? Type YES to continue: ").strip()
    if answer != "YES":
        print("Cancelled.")
        sys.exit(1)


def connect_single(ip: str) -> Tello:
    drone = Tello(host=ip)
    drone.connect()
    battery = drone.get_battery()
    print(f"Connected to Tello {ip}, battery={battery}%")
    if battery < 20:
        raise RuntimeError("Battery is below 20%. Charge before flight.")
    return drone


def run_single(args: argparse.Namespace) -> None:
    confirm(args.action, args.yes)
    drone = connect_single(args.ip)
    try:
        if args.action == "takeoff":
            drone.takeoff()
        elif args.action == "land":
            drone.land()
        elif args.action == "left":
            drone.move_left(args.distance)
        elif args.action == "right":
            drone.move_right(args.distance)
        elif args.action == "forward":
            drone.move_forward(args.distance)
        elif args.action == "back":
            drone.move_back(args.distance)
        elif args.action == "status":
            print(f"Battery: {drone.get_battery()}%")
        elif args.action == "demo":
            drone.takeoff()
            time.sleep(2)
            drone.move_left(args.distance)
            time.sleep(1)
            drone.move_right(args.distance)
            time.sleep(1)
            drone.land()
    finally:
        drone.end()


def connect_swarm(ips: list[str]) -> TelloSwarm:
    swarm = TelloSwarm.fromIps(ips)
    swarm.connect()
    batteries = []
    for tello in swarm.tellos:
        try:
            batteries.append(tello.get_battery())
        except Exception:
            batteries.append(-1)
    print(f"Connected swarm: {list(zip(ips, batteries))}")
    low = [battery for battery in batteries if battery >= 0 and battery < 20]
    if low:
        swarm.end()
        raise RuntimeError("At least one drone battery is below 20%. Charge before flight.")
    return swarm


def swarm_command(action: str, distance: int) -> Callable:
    def command(_, tello: Tello):
        if action == "takeoff":
            tello.takeoff()
        elif action == "land":
            tello.land()
        elif action == "left":
            tello.move_left(distance)
        elif action == "right":
            tello.move_right(distance)
        elif action == "forward":
            tello.move_forward(distance)
        elif action == "back":
            tello.move_back(distance)
        elif action == "status":
            print(f"{tello.get_own_udp_object()['host']} battery={tello.get_battery()}%")
        else:
            raise ValueError(f"Unsupported swarm action: {action}")

    return command


def run_swarm(args: argparse.Namespace) -> None:
    confirm(args.action, args.yes)
    swarm = connect_swarm(args.ips)
    try:
        if args.action == "demo":
            swarm.parallel(swarm_command("takeoff", args.distance))
            time.sleep(3)
            swarm.parallel(swarm_command("left", args.distance))
            time.sleep(2)
            swarm.parallel(swarm_command("right", args.distance))
            time.sleep(2)
            swarm.parallel(swarm_command("land", args.distance))
            return

        swarm.parallel(swarm_command(args.action, args.distance))
    finally:
        swarm.end()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Control one Tello or a three-drone Tello swarm.")
    parser.add_argument(
        "mode",
        choices=["single", "swarm"],
        help="Use 'single' for one default Tello Wi-Fi connection, 'swarm' for multiple IPs.",
    )
    parser.add_argument(
        "action",
        choices=["status", "takeoff", "land", "left", "right", "forward", "back", "demo"],
        help="Command to execute.",
    )
    parser.add_argument("--ip", default=DEFAULT_SINGLE_IP, help="Single Tello IP. Default: 192.168.10.1")
    parser.add_argument(
        "--ips",
        type=parse_ips,
        default=DEFAULT_SWARM_IPS,
        help="Comma-separated swarm IPs. Example: 192.168.1.101,192.168.1.102,192.168.1.103",
    )
    parser.add_argument("--distance", type=int, default=30, help="Move distance in cm. Default: 30")
    parser.add_argument("--yes", action="store_true", help="Skip safety confirmation prompt.")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.mode == "single":
        run_single(args)
    else:
        run_swarm(args)


if __name__ == "__main__":
    main()
