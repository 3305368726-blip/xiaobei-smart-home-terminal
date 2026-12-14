from __future__ import annotations

import argparse
import time

import serial


EXPECTED = "gaincheck=0,2000,-2000,32767,-32768,32767,-32768"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", required=True)
    args = parser.parse_args()

    with serial.Serial(
        port=args.port,
        baudrate=115200,
        timeout=0.1,
        write_timeout=2.0,
    ) as port:
        port.dtr = False
        port.rts = False
        time.sleep(0.5)
        while port.read(4096):
            pass

        port.write(b"gaincheck\n")
        port.flush()
        deadline = time.monotonic() + 3.0
        transcript = ""
        while time.monotonic() < deadline:
            chunk = port.read(4096)
            if not chunk:
                continue
            transcript += chunk.decode("utf-8", errors="replace")
            if EXPECTED in transcript:
                print(EXPECTED)
                return 0
            if "unknown command: gaincheck" in transcript:
                print(transcript, end="")
                return 1

    print(transcript, end="")
    print(f"missing expected output: {EXPECTED}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
