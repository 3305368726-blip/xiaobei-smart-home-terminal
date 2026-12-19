from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from threading import RLock

_SUPPORTED_SUFFIXES = {".flac", ".mp3", ".wav", ".m4a", ".ogg", ".opus"}
_TRACK_ID_PATTERN = re.compile(r"^[a-zA-Z0-9_-]+$")
_NEXT_PATTERN = re.compile(r"下一首|下一曲|切歌|换一首|换首歌")
_STOP_PATTERN = re.compile(
    r"(?:停止|关闭|关掉|别放).*(?:音乐|歌曲?)"
    r"|(?:音乐|歌曲?).*(?:停止|关闭|关掉)"
)
_PAUSE_PATTERN = re.compile(
    r"(?:暂停).*(?:音乐|播放|歌曲?)"
    r"|(?:音乐|歌曲?|播放).*(?:暂停)"
)
_PLAY_PATTERN = re.compile(
    r"播放音乐|放音乐|放首歌|来首歌|听音乐|播放歌曲|"
    r"开始播放|继续播放|继续音乐|播放(?:一首)?歌"
)


@dataclass(frozen=True)
class MusicTrack:
    track_id: str
    title: str
    artist: str
    path: Path

    @property
    def stream_path(self) -> str:
        return f"/v1/music/stream/{self.track_id}"


@dataclass(frozen=True)
class MusicCommand:
    reply: str
    action: str | None = None
    track: MusicTrack | None = None


@dataclass
class _DeviceMusicState:
    index: int | None = None
    paused: bool = False


class MusicService:
    def __init__(self, music_dir: str | Path) -> None:
        self.music_dir = Path(music_dir)
        self._lock = RLock()
        self._states: dict[str, _DeviceMusicState] = {}

    def tracks(self) -> list[MusicTrack]:
        with self._lock:
            return self._scan_tracks()

    def track(self, track_id: str) -> MusicTrack | None:
        return next(
            (track for track in self.tracks() if track.track_id == track_id),
            None,
        )

    def handle_command(self, text: str, device_id: str) -> MusicCommand | None:
        normalized = re.sub(r"[\s，。！？、,.!?]", "", text.strip())
        if not normalized:
            return None

        with self._lock:
            state = self._states.setdefault(device_id, _DeviceMusicState())
            tracks = self._scan_tracks()
            has_active_track = state.index is not None

            if _STOP_PATTERN.search(normalized) or (
                normalized in {"停止", "停止播放"} and has_active_track
            ):
                if not has_active_track and not tracks:
                    return MusicCommand("音乐库暂时没有可播放的曲目。")
                if not has_active_track:
                    return MusicCommand("当前没有正在播放的音乐。")
                state.paused = True
                return MusicCommand("音乐已停止。", action="stop")

            if _PAUSE_PATTERN.search(normalized) or (
                normalized == "暂停" and has_active_track
            ):
                if not has_active_track:
                    return MusicCommand("当前没有正在播放的音乐。")
                state.paused = True
                return MusicCommand("音乐已暂停。", action="pause")

            if _NEXT_PATTERN.search(normalized):
                if not tracks:
                    return MusicCommand("音乐库暂时没有可播放的曲目。")
                state.index = (
                    0 if state.index is None else (state.index + 1) % len(tracks)
                )
                state.paused = False
                track = tracks[state.index]
                return MusicCommand(
                    f"正在播放《{track.title}》。",
                    action="play",
                    track=track,
                )

            wants_continue = normalized in {"继续", "继续播放", "播放"}
            if _PLAY_PATTERN.search(normalized) or wants_continue:
                if not tracks:
                    return MusicCommand("音乐库暂时没有可播放的曲目。")
                if (
                    state.index is None
                    or state.index >= len(tracks)
                    or not has_active_track
                ):
                    state.index = 0
                state.paused = False
                track = tracks[state.index]
                return MusicCommand(
                    f"正在播放《{track.title}》。",
                    action="play",
                    track=track,
                )

        return None

    def _scan_tracks(self) -> list[MusicTrack]:
        if not self.music_dir.is_dir():
            return []
        manifest_tracks = self._load_manifest()
        if manifest_tracks:
            return manifest_tracks

        tracks: list[MusicTrack] = []
        for path in sorted(self.music_dir.iterdir()):
            if not path.is_file() or path.suffix.lower() not in _SUPPORTED_SUFFIXES:
                continue
            slug = re.sub(r"[^a-z0-9]+", "-", path.stem.lower()).strip("-")
            track_id = slug or hashlib.sha1(
                path.name.encode("utf-8")
            ).hexdigest()[:12]
            tracks.append(
                MusicTrack(
                    track_id=track_id,
                    title=path.stem.replace("_", " ").replace("-", " ").title(),
                    artist="Xiaoyu Studio",
                    path=path,
                )
            )
        return tracks

    def _load_manifest(self) -> list[MusicTrack]:
        manifest_path = self.music_dir / "music_manifest.json"
        if not manifest_path.is_file():
            return []
        try:
            payload = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        if not isinstance(payload, list):
            return []

        root = self.music_dir.resolve()
        tracks: list[MusicTrack] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            track_id = str(item.get("track_id", "")).strip()
            filename = str(item.get("file", "")).strip()
            if not track_id or not filename or not _TRACK_ID_PATTERN.fullmatch(track_id):
                continue
            path = (root / filename).resolve()
            if not path.is_relative_to(root) or not path.is_file():
                continue
            tracks.append(
                MusicTrack(
                    track_id=track_id,
                    title=str(item.get("title") or track_id),
                    artist=str(item.get("artist") or "Xiaoyu Studio"),
                    path=path,
                )
            )
        return tracks
