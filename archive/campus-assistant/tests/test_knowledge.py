"""Archived campus knowledge-base tests."""
from pathlib import Path

import pytest

from app.knowledge import KnowledgeBase

KNOWLEDGE_PATH = Path(__file__).parents[1] / "data" / "knowledge.json"


@pytest.fixture(scope="module")
def knowledge() -> KnowledgeBase:
    return KnowledgeBase.from_file(KNOWLEDGE_PATH)


def test_knowledge_base_contains_sixty_entries(knowledge: KnowledgeBase) -> None:
    assert len(knowledge.entries) == 60


def test_library_weekend_question_matches_library_entry(knowledge: KnowledgeBase) -> None:
    hits = knowledge.search("图书馆周末几点关门", top_k=3)

    assert hits
    assert hits[0].entry.id == "library-weekend"
    assert "周末" in hits[0].entry.answer


def test_canteen_synonym_matches_lunch_entry(knowledge: KnowledgeBase) -> None:
    hits = knowledge.search("中午哪里能吃饭", top_k=3)

    assert hits
    assert hits[0].entry.id == "dining-lunch"


def test_unrelated_question_returns_no_hit(knowledge: KnowledgeBase) -> None:
    assert knowledge.search("量子纠缠的贝尔不等式怎么证明", top_k=3) == []


def test_fixed_campus_question_set_reaches_ninety_percent(knowledge: KnowledgeBase) -> None:
    cases = {
        "秋季学期什么时候开学": "calendar-fall-open",
        "教学楼晚上几点关": "calendar-class-time",
        "早餐几点开始": "dining-breakfast",
        "食堂最晚几点还能吃饭": "dining-late-night",
        "图书馆考试周开馆吗": "library-exam",
        "借的书能续借几次": "library-renew",
        "周末校车怎么走": "shuttle-weekend",
        "校园卡丢了怎么办": "card-lost",
        "失物招领在哪里": "lost-found-location",
        "宿舍灯坏了怎么报修": "repair-dorm",
        "医务室几点开门": "health-clinic-hours",
        "遇到紧急危险找谁": "health-emergency",
        "成绩单在哪里打印": "service-transcript",
        "怎么申请请假": "service-leave",
        "体育馆怎么预约": "sports-booking",
        "游泳馆开放时间": "sports-pool",
        "社团怎么加入": "sports-clubs",
        "校历在哪里看": "calendar-overview",
        "校园网坏了找谁": "repair-internet",
        "校内丢了贵重物品怎么办": "lost-found-valuables",
    }

    correct = 0
    for query, expected_id in cases.items():
        hits = knowledge.search(query, top_k=1)
        correct += bool(hits and hits[0].entry.id == expected_id)

    assert correct / len(cases) >= 0.9


def test_entries_do_not_reference_real_campus_identity(knowledge: KnowledgeBase) -> None:
    serialized = knowledge.to_json().lower()

    for forbidden in ("南京大学", "仙林校区", "鼓楼校区", "汉口路", "栖霞区"):
        assert forbidden not in serialized
