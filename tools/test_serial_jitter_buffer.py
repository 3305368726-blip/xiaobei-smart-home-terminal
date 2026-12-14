from __future__ import annotations

import argparse
import re
import time

import serial


RESULT_PATTERN = re.compile(
    r"queuecheck done result=ESP_OK queued_bytes=(\d+) capacity=(\d+)"
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", required=True)
    parser.add_argument("--seconds", type=int, default=4)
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

        port.write(f"queuecheck {args.seconds}\n".encode("ascii"))
        port.flush()
        deadline = time.monotonic() + args.seconds + 8.0
        transcript = ""
        while time.monotonic() < deadline:
            chunk = port.read(4096)
            if not chunk:
                continue
            transcript += chunk.decode("utf-8", errors="replace")
            match = RESULT_PATTERN.search(transcript)
            if match is not None:
                print(match.group(0))
                return 0
            if "unknown command: queuecheck" in transcript:
                print(transcript, end="")
                return 1

    print(transcript, end="")
    print("missing expected queuecheck result")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
