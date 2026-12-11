"""Publish synthetic EM320-TH decoded uplinks using the Mosquitto CLI."""

import argparse
import json
import math
import os
import subprocess
import time
from pathlib import Path

from build_config import EXPECTED


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publisher", required=True)
    parser.add_argument("--port", type=int, default=18884)
    parser.add_argument("--heat-file", type=Path, required=True)
    parser.add_argument("--interval", type=float, default=10)
    args = parser.parse_args()
    started = time.monotonic()
    while True:
        elapsed = time.monotonic() - started
        for index, (_, sensor) in enumerate(EXPECTED[:15]):
            temperature = 3.0 + 0.08 * index + 0.2 * math.sin(elapsed / 31 + index)
            if index == 0 and args.heat_file.exists():
                temperature += 6.5
            payload = {"devEUI": f"240000000000{index + 1:04x}", "deviceName": sensor,
                       "temperature": round(temperature, 1), "humidity": 55.0,
                       "battery": 92, "applicationID": "1"}
            subprocess.run([args.publisher, "-h", "127.0.0.1", "-p", str(args.port),
                            "-t", "cold-storage/milesight/uplink", "-q", "1", "-m",
                            json.dumps(payload)], check=True, env=os.environ)
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
