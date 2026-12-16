from __future__ import annotations

import argparse
import time

import serial


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", required=True)
    parser.add_argument("--command", default="speaker")
    parser.add_argument("--seconds", type=float, default=8.0)
    parser.add_argument("--delay", type=float, default=0.5)
    args = parser.parse_args()

    with serial.Serial(
        port=args.port,
        baudrate=115200,
        timeout=0.1,
        write_timeout=2.0,
    ) as port:
        port.dtr = False
        port.rts = False
        time.sleep(args.delay)
        while port.read(4096):
            pass

        port.write((args.command + "\n").encode("ascii"))
        port.flush()
        deadline = time.monotonic() + args.seconds
        while time.monotonic() < deadline:
            data = port.read(4096)
            if data:
                print(data.decode("utf-8", errors="replace"), end="", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
