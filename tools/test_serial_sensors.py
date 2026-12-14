from __future__ import annotations

import argparse
import re
import time

import serial


AIR_PARSE_PATTERN = re.compile(
    r"airparse valid=1 hcho_mg_m3=0\.005 tvoc_mg_m3=0\.040 "
    r"eco2_ppm=418 temp_c=26\.89 humidity_pct=66\.65 aqi=14 eco_ppm=0\.0"
)
SENSORS_PATTERN = re.compile(
    r"sensors pir_level=[01] light_raw=\d+ air_valid=[01] dht_valid=[01]"
)


def _send_and_wait(port: serial.Serial, command: str, pattern: re.Pattern[str]) -> str:
    port.write(command.encode("ascii") + b"\n")
    port.flush()
    deadline = time.monotonic() + 5.0
    transcript = ""
    while time.monotonic() < deadline:
        chunk = port.read(4096)
        if not chunk:
            continue
        transcript += chunk.decode("utf-8", errors="replace")
        match = pattern.search(transcript)
        if match is not None:
            return match.group(0)
        if f"unknown command: {command.split()[0]}" in transcript:
            raise RuntimeError(transcript)
    raise TimeoutError(f"missing response for {command!r}: {transcript}")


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

        print(_send_and_wait(port, "airparse", AIR_PARSE_PATTERN))
        print(_send_and_wait(port, "sensors", SENSORS_PATTERN))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
