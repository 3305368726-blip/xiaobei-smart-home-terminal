from __future__ import annotations

import re
from dataclasses import dataclass

_CONTROL_PATTERN = re.compile(r"切换|切到|切回|回到|显示|打开|换成|调成")
_DATA_PATTERN = re.compile(
    r"数据(?:页|页面|模式|界面|显示)?|传感器(?:数据|页|页面)?|主界面"
)
_FACE_PATTERN = re.compile(r"表情(?:页|页面|模式|界面)?|眼睛")
_ANSWER_PATTERN = re.compile(
    r"回答(?:页|页面|模式|界面)?|刚才的回答|上一次的回答|最近回答"
)
_PUNCTUATION_PATTERN = re.compile(r"[\s，。！？、,.!?]")

_REPLIES = {
    "data": "好的，已切换到数据页面。",
    "face": "好的，已切换到表情页面。",
    "answer": "好的，已显示最近的回答。",
}


@dataclass(frozen=True, slots=True)
class DisplayCommandOutcome:
    mode: str
    text: str


class DisplayCommandHandler:
    def handle(self, text: str) -> DisplayCommandOutcome | None:
        normalized = _PUNCTUATION_PATTERN.sub("", text.strip())
        if not normalized or not _CONTROL_PATTERN.search(normalized):
            return None

        targets = [
            (match.start(), mode)
            for pattern, mode in (
                (_DATA_PATTERN, "data"),
                (_FACE_PATTERN, "face"),
                (_ANSWER_PATTERN, "answer"),
            )
            for match in pattern.finditer(normalized)
        ]
        if not targets:
            return None
        _, mode = max(targets, key=lambda item: item[0])
        return DisplayCommandOutcome(mode=mode, text=_REPLIES[mode])
