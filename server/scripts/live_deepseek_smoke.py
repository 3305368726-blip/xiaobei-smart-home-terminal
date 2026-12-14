from __future__ import annotations

import argparse
import asyncio
import io
import json
import sys
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.deepseek import DeepSeekClient


def read_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        values[key] = value
    return values


def pcm_to_wav(pcm: bytes, *, sample_rate: int) -> bytes:
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(pcm)
    return output.getvalue()


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--env-file", default="/etc/xiaobei/xiaobei.env")
    args = parser.parse_args()
    config = read_env_file(Path(args.env_file))
    client = DeepSeekClient(
        api_key=config["DEEPSEEK_API_KEY"],
        base_url=config.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
        model=config.get("DEEPSEEK_MODEL", "deepseek-flash"),
    )
    try:
        prompt = "图书馆周末几点关门"
        pcm = b"".join([chunk async for chunk in client.synthesize(prompt)])
        transcript = await client.transcribe(pcm_to_wav(pcm, sample_rate=24000))
        reply = await client.reply(
            [
                {
                    "role": "system",
                    "content": "你是校园助理小北，只用一句简短中文回答。",
                },
                {"role": "user", "content": transcript},
            ]
        )
        reply_pcm = b"".join([chunk async for chunk in client.synthesize(reply)])
        print(
            json.dumps(
                {
                    "tts_pcm_bytes": len(pcm),
                    "transcript": transcript,
                    "reply": reply,
                    "reply_pcm_bytes": len(reply_pcm),
                },
                ensure_ascii=False,
            )
        )
    finally:
        await client.aclose()


if __name__ == "__main__":
    asyncio.run(main())
