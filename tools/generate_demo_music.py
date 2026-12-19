"""Original procedural music for Xiaoyu; no third-party samples are used."""

from __future__ import annotations

import argparse
import json
import math
import random
import struct
import wave
from pathlib import Path

SAMPLE_RATE = 32000
TAU = 2.0 * math.pi

TRACKS = (
    {
        "track_id": "morning-circuit",
        "title": "Morning Circuit",
        "bpm": 92,
        "seed": 101,
        "chords": (
            (48, (60, 64, 67, 71)),
            (45, (57, 60, 64, 67)),
            (41, (53, 57, 60, 64)),
            (43, (55, 59, 62, 64)),
        ),
        "melody": (72, 76, 74, 79, 76, 74, 72, 67),
        "wave": "soft",
    },
    {
        "track_id": "warm-window",
        "title": "Warm Window",
        "bpm": 76,
        "seed": 202,
        "chords": (
            (50, (62, 66, 69, 73)),
            (47, (59, 62, 66, 69)),
            (43, (55, 59, 62, 66)),
            (45, (57, 61, 64, 66)),
        ),
        "melody": (74, 78, 81, 78, 76, 74, 69, 71),
        "wave": "sine",
    },
    {
        "track_id": "quiet-orbit",
        "title": "Quiet Orbit",
        "bpm": 84,
        "seed": 303,
        "chords": (
            (45, (57, 60, 64, 67, 71)),
            (41, (53, 57, 60, 64)),
            (48, (60, 64, 67, 71)),
            (43, (55, 59, 62, 64)),
        ),
        "melody": (69, 72, 76, 74, 72, 69, 67, 64),
        "wave": "soft",
    },
)


def midi_to_hz(note: int) -> float:
    return 440.0 * (2.0 ** ((note - 69) / 12.0))


def add_tone(
    left: list[float],
    right: list[float],
    *,
    start_frame: int,
    duration_seconds: float,
    frequency: float,
    amplitude: float,
    pan: float,
    waveform: str,
    attack: float,
    release: float,
    decay: float | None = None,
) -> None:
    total_frames = int(duration_seconds * SAMPLE_RATE)
    end_frame = min(start_frame + total_frames, len(left))
    if start_frame >= end_frame:
        return
    attack_frames = max(1, int(attack * SAMPLE_RATE))
    release_frames = max(1, int(release * SAMPLE_RATE))
    pan_left = math.cos((pan + 1.0) * math.pi / 4.0)
    pan_right = math.sin((pan + 1.0) * math.pi / 4.0)
    phase_step = TAU * frequency / SAMPLE_RATE

    for frame in range(start_frame, end_frame):
        local = frame - start_frame
        elapsed = local / SAMPLE_RATE
        envelope = 1.0
        if local < attack_frames:
            envelope = local / attack_frames
        remaining = end_frame - frame
        if remaining < release_frames:
            envelope *= remaining / release_frames
        if decay is not None:
            envelope *= math.exp(-elapsed / decay)
        phase = phase_step * local
        if waveform == "soft":
            sample = (
                math.sin(phase)
                + 0.28 * math.sin(phase * 2.0)
                + 0.10 * math.sin(phase * 3.0)
            ) / 1.38
        elif waveform == "triangle":
            sample = (2.0 / math.pi) * math.asin(math.sin(phase))
        else:
            sample = math.sin(phase)
        value = sample * amplitude * envelope
        left[frame] += value * pan_left
        right[frame] += value * pan_right


def add_percussion(
    left: list[float],
    right: list[float],
    *,
    start_frame: int,
    kick: bool,
    rng: random.Random,
) -> None:
    duration = 0.16 if kick else 0.055
    frames = min(int(duration * SAMPLE_RATE), len(left) - start_frame)
    if frames <= 0:
        return
    if kick:
        for index in range(frames):
            progress = index / frames
            frequency = 76.0 - 30.0 * progress
            value = math.sin(TAU * frequency * index / SAMPLE_RATE)
            value *= 0.09 * (1.0 - progress) ** 2
            left[start_frame + index] += value
            right[start_frame + index] += value
    else:
        previous = 0.0
        for index in range(frames):
            noise = rng.uniform(-1.0, 1.0)
            value = (noise - previous) * 0.012 * (1.0 - index / frames)
            previous = noise
            left[start_frame + index] += value * 0.75
            right[start_frame + index] += value


def synthesize(track: dict, duration_seconds: float) -> tuple[list[float], list[float]]:
    total_frames = int(duration_seconds * SAMPLE_RATE)
    left = [0.0] * total_frames
    right = [0.0] * total_frames
    beat_seconds = 60.0 / track["bpm"]
    bar_seconds = beat_seconds * 4.0
    rng = random.Random(track["seed"])
    chords = track["chords"]
    melody = track["melody"]
    bar_index = 0
    time_seconds = 0.0
    while time_seconds < duration_seconds:
        bass_note, chord_notes = chords[bar_index % len(chords)]
        bar_start = int(time_seconds * SAMPLE_RATE)

        for note_index, note in enumerate(chord_notes):
            add_tone(
                left,
                right,
                start_frame=bar_start,
                duration_seconds=bar_seconds * 0.96,
                frequency=midi_to_hz(note),
                amplitude=0.036,
                pan=(-0.45 + note_index * 0.3),
                waveform="sine",
                attack=0.22,
                release=0.45,
            )

        for beat in range(4):
            beat_start = bar_start + int(beat * beat_seconds * SAMPLE_RATE)
            add_tone(
                left,
                right,
                start_frame=beat_start,
                duration_seconds=beat_seconds * 0.72,
                frequency=midi_to_hz(bass_note),
                amplitude=0.11,
                pan=0.0,
                waveform="soft",
                attack=0.015,
                release=0.08,
                decay=0.42,
            )
            add_percussion(
                left,
                right,
                start_frame=beat_start,
                kick=beat in (0, 2),
                rng=rng,
            )

        arp_pattern = (0, 2, 1, 3, 2, 1, 3, 2)
        for eighth in range(8):
            note = chord_notes[arp_pattern[eighth] % len(chord_notes)] + 12
            start_frame = bar_start + int(eighth * beat_seconds * 0.5 * SAMPLE_RATE)
            add_tone(
                left,
                right,
                start_frame=start_frame,
                duration_seconds=beat_seconds * 0.42,
                frequency=midi_to_hz(note),
                amplitude=0.055,
                pan=-0.55 if eighth % 2 == 0 else 0.55,
                waveform="triangle",
                attack=0.005,
                release=0.06,
                decay=0.18,
            )
            add_percussion(
                left,
                right,
                start_frame=start_frame,
                kick=False,
                rng=rng,
            )

        for eighth in range(0, 8, 2):
            note = melody[(bar_index * 3 + eighth) % len(melody)]
            start_frame = bar_start + int(eighth * beat_seconds * 0.5 * SAMPLE_RATE)
            add_tone(
                left,
                right,
                start_frame=start_frame,
                duration_seconds=beat_seconds * 0.8,
                frequency=midi_to_hz(note),
                amplitude=0.042,
                pan=0.18 if eighth % 4 == 0 else -0.18,
                waveform=track["wave"],
                attack=0.04,
                release=0.2,
                decay=0.65,
            )

        time_seconds += bar_seconds
        bar_index += 1

    peak = max(max(abs(value) for value in left), max(abs(value) for value in right), 0.001)
    scale = min(0.88 / peak, 1.0)
    for index in range(total_frames):
        left[index] *= scale
        right[index] *= scale
    return left, right


def write_wav(path: Path, left: list[float], right: list[float]) -> None:
    frames = bytearray()
    for left_sample, right_sample in zip(left, right):
        frames.extend(
            struct.pack(
                "<hh",
                max(-32767, min(32767, int(left_sample * 32767))),
                max(-32767, min(32767, int(right_sample * 32767))),
            )
        )
    with wave.open(str(path), "wb") as output:
        output.setnchannels(2)
        output.setsampwidth(2)
        output.setframerate(SAMPLE_RATE)
        output.writeframes(frames)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate original procedural music for Xiaoyu's private music library."
    )
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--duration", type=float, default=36.0)
    parser.add_argument("--extension", choices=("wav", "flac"), default="wav")
    args = parser.parse_args()

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest = []
    for track in TRACKS:
        left, right = synthesize(track, args.duration)
        wav_path = output_dir / f"{track['track_id']}.wav"
        write_wav(wav_path, left, right)
        manifest.append(
            {
                "track_id": track["track_id"],
                "file": f"{track['track_id']}.{args.extension}",
                "title": track["title"],
                "artist": "Xiaoyu Studio",
            }
        )
        print(f"generated {wav_path} ({args.duration:.0f}s)")
    (output_dir / "music_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
