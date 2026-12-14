from __future__ import annotations

import argparse
import asyncio
import json
import os
from uuid import uuid4

from websockets.asyncio.client import connect


async def main() -> None:
    parser = argparse.ArgumentParser(description="Run one live Xiaobei voice turn")
    parser.add_argument(
        "--url",
        default="wss://115-29-185-41.sslip.io/v1/device/session",
    )
    parser.add_argument(
        "--device-id",
        default=os.environ.get("XIAOBEI_DEVICE_ID", "xiaobei-01"),
    )
    parser.add_argument("--seconds", type=float, default=1.0)
    args = parser.parse_args()

    token = os.environ.get("XIAOBEI_DEVICE_TOKEN")
    if not token:
        raise SystemExit("XIAOBEI_DEVICE_TOKEN is required")

    turn_id = f"smoke-{uuid4()}"
    pcm = b"\x00\x00" * int(16000 * args.seconds)
    async with connect(
        args.url,
        additional_headers={"Authorization": f"Bearer {token}"},
        max_size=2 * 1024 * 1024,
    ) as websocket:
        await websocket.send(
            json.dumps(
                {
                    "type": "hello",
                    "protocol": 1,
                    "device_id": args.device_id,
                    "fw_version": "smoke",
                },
                ensure_ascii=False,
            )
        )
        ready = json.loads(await websocket.recv())
        if ready.get("type") != "ready":
            raise SystemExit(f"Unexpected handshake: {ready}")
        await websocket.recv()
        await websocket.send(json.dumps({"type": "utterance_start", "turn_id": turn_id}))
        await websocket.recv()
        await websocket.send(pcm)
        await websocket.send(
            json.dumps(
                {
                    "type": "utterance_end",
                    "turn_id": turn_id,
                    "duration_ms": int(args.seconds * 1000),
                }
            )
        )
        audio_bytes = 0
        while True:
            message = await websocket.recv()
            if isinstance(message, bytes):
                audio_bytes += len(message)
                continue
            event = json.loads(message)
            print(json.dumps(event, ensure_ascii=False))
            if event.get("type") == "error":
                raise SystemExit(1)
            if event.get("type") == "audio_end":
                break
        print(f"PCM bytes received: {audio_bytes}")


if __name__ == "__main__":
    asyncio.run(main())
