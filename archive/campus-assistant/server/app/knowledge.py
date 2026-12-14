"""Archived campus knowledge-base implementation."""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

_PUNCTUATION = re.compile(r"[^\w\u3400-\u9fff]+", re.UNICODE)
_STOP_BIGRAMS = {
    "怎么",
    "什么",
    "哪里",
    "几点",
    "时候",
    "可以",
    "一下",
    "的话",
    "请问",
}
_SYNONYMS = {
    "饭堂": "食堂",
    "吃饭": "用餐",
    "闭馆": "关门",
    "开放": "开门",
    "寝室的": "宿舍",
}


def _normalize(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text).lower()
    for source, target in _SYNONYMS.items():
        normalized = normalized.replace(source, target)
    return _PUNCTUATION.sub(" ", normalized).strip()


def _bigrams(text: str) -> set[str]:
    compact = _normalize(text).replace(" ", "")
    return {
        compact[index : index + 2]
        for index in range(len(compact) - 1)
        if compact[index : index + 2] not in _STOP_BIGRAMS
    }


@dataclass(frozen=True)
class KnowledgeEntry:
    id: str
    category: str
    title: str
    questions: tuple[str, ...]
    answer: str
    effective_from: str
    effective_to: str
    updated_at: str
    source_note: str
    keywords: tuple[str, ...] = ()


@dataclass(frozen=True)
class KnowledgeHit:
    entry: KnowledgeEntry
    score: float


class KnowledgeBase:
    def __init__(self, entries: list[KnowledgeEntry]) -> None:
        self.entries = tuple(entries)

    @classmethod
    def from_file(cls, path: Path) -> KnowledgeBase:
        raw = json.loads(path.read_text(encoding="utf-8"))
        entries = [
            KnowledgeEntry(
                id=item["id"],
                category=item["category"],
                title=item["title"],
                questions=tuple(item["questions"]),
                answer=item["answer"],
                effective_from=item["effective_from"],
                effective_to=item["effective_to"],
                updated_at=item["updated_at"],
                source_note=item["source_note"],
                keywords=tuple(item.get("keywords", ())),
            )
            for item in raw["entries"]
        ]
        return cls(entries)

    def search(self, query: str, *, top_k: int = 3) -> list[KnowledgeHit]:
        normalized_query = _normalize(query)
        if not normalized_query:
            return []
        query_bigrams = _bigrams(query)

        scored: list[KnowledgeHit] = []
        for entry in self.entries:
            question_texts = [_normalize(question) for question in entry.questions]
            exact_match = any(
                normalized_query in question or question in normalized_query
                for question in question_texts
                if len(question) >= 4
            )
            keyword_match = any(
                _normalize(keyword) in normalized_query for keyword in entry.keywords
            )
            content = " ".join(
                (
                    entry.title,
                    entry.category,
                    *entry.questions,
                    *entry.keywords,
                )
            )
            overlap = query_bigrams & _bigrams(content)
            if not exact_match and not keyword_match and len(overlap) < 3:
                continue

            score = (10.0 if exact_match else 0.0) + overlap.__len__() * 0.2
            if keyword_match:
                score += 3.0
            if entry.title and _normalize(entry.title) in normalized_query:
                score += 2.0
            scored.append(KnowledgeHit(entry=entry, score=score))

        scored.sort(key=lambda hit: (-hit.score, hit.entry.id))
        return scored[:top_k]

    def to_json(self) -> str:
        return json.dumps(
            [
                {
                    "id": entry.id,
                    "category": entry.category,
                    "title": entry.title,
                    "questions": entry.questions,
                    "answer": entry.answer,
                    "effective_from": entry.effective_from,
                    "effective_to": entry.effective_to,
                    "updated_at": entry.updated_at,
                    "source_note": entry.source_note,
                    "keywords": entry.keywords,
                }
                for entry in self.entries
            ],
            ensure_ascii=False,
        )
