"""Archived campus-assistant conversation implementation."""
from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from app.knowledge import KnowledgeBase

SYSTEM_PROMPT = """你是江北大学校园生活助理“小北”。
用友好、自然、简洁的中文回答，不假装真人，不使用客服腔。
每次回答1到4句，不使用Markdown、表情符号、网页链接或长列表。
校园事项必须优先依据提供的江北大学演示资料；资料中没有明确答案时，必须说“暂无江北大学正式资料”，不得编造校历、电话、地点或规则。
涉及生命危险、违法犯罪、自伤或火灾时，提示联系身边可信任的人并拨打120、110或119，不冒充专业救援。
"""

_WEATHER_PATTERN = re.compile(r"天气|温度|下雨|降雨|冷不冷|热不热")
_TIME_PATTERN = re.compile(
    r"现在几点|当前时间|今天(?:是)?几号|今天.*星期几|(?:现在|今天).*?(?:日期|时间)"
)


@dataclass(frozen=True)
class ConversationAnswer:
    text: str
    history: list[dict[str, str]]
    source_ids: tuple[str, ...]


class ConversationService:
    def __init__(
        self,
        *,
        chat: object,
        weather: object,
        knowledge: KnowledgeBase,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self.chat = chat
        self.weather = weather
        self.knowledge = knowledge
        self.now = now or (lambda: datetime.now(ZoneInfo("Asia/Shanghai")))

    async def answer(
        self,
        text: str,
        *,
        history: Sequence[dict[str, str]],
    ) -> ConversationAnswer:
        live_context: list[str] = []
        if _TIME_PATTERN.search(text):
            current = self.now()
            live_context.append(current.strftime("当前时间是%Y年%m月%d日 %H:%M"))
        if _WEATHER_PATTERN.search(text):
            live_context.append(await self.weather.current_summary())

        hits = self.knowledge.search(text, top_k=3)
        if hits:
            knowledge_text = "\n".join(
                f"[{hit.entry.id}] {hit.entry.title}：{hit.entry.answer}" for hit in hits
            )
        else:
            knowledge_text = "暂无江北大学正式资料。一般性建议必须明确说明不是校方资料。"

        context = "\n".join(live_context) if live_context else "无额外实时信息。"
        user_prompt = (
            f"实时信息：\n{context}\n\n"
            f"江北大学演示资料：\n{knowledge_text}\n\n"
            f"用户问题：{text.strip()}"
        )
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            *list(history),
            {"role": "user", "content": user_prompt},
        ]
        reply = await self.chat.reply(messages)

        updated_history = [
            *list(history),
            {"role": "user", "content": text.strip()},
            {"role": "assistant", "content": reply},
        ][-12:]
        return ConversationAnswer(
            text=reply,
            history=updated_history,
            source_ids=tuple(hit.entry.id for hit in hits),
        )
