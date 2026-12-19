from __future__ import annotations

import pytest

from app.display_commands import DisplayCommandHandler


@pytest.mark.parametrize(
    ("text", "mode"),
    [
        ("切换到数据模式", "data"),
        ("显示数据页", "data"),
        ("显示传感器数据", "data"),
        ("把屏幕切回数据界面", "data"),
        ("显示表情", "face"),
        ("切到表情模式", "face"),
        ("显示眼睛", "face"),
        ("屏幕显示表情页", "face"),
        ("显示刚才的回答", "answer"),
        ("切换到回答模式", "answer"),
        ("回到回答页面", "answer"),
    ],
)
def test_display_command_modes(text: str, mode: str) -> None:
    outcome = DisplayCommandHandler().handle(text)

    assert outcome is not None
    assert outcome.mode == mode
    assert outcome.text


@pytest.mark.parametrize(
    "text",
    [
        "无锡现在温度多少",
        "显示温度",
        "显示客厅灯的状态",
        "打开客厅灯",
        "眼睛能看到吗",
        "",
    ],
)
def test_non_display_questions_are_not_display_commands(text: str) -> None:
    assert DisplayCommandHandler().handle(text) is None
