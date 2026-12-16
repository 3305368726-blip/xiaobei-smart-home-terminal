from __future__ import annotations

from datetime import UTC, datetime

from app.commands import HomeCommandHandler
from app.conversation import ConversationService
from app.devices import DeviceRegistry
from app.home import HomeController, HomeLayout
from app.security import hash_token
from app.telemetry import TelemetryStore


class FakeChat:
    def __init__(self) -> None:
        self.calls = 0
        self.messages: list[dict[str, str]] = []

    async def reply(self, messages: list[dict[str, str]]) -> str:
        self.calls += 1
        self.messages = messages
        return "普通闲聊回答。"


class FakeWeather:
    async def current_summary(self) -> str:
        return "无锡晴。"


def fixed_now() -> datetime:
    return datetime(2026, 12, 16, 10, 0, tzinfo=UTC)


def create_home() -> tuple[HomeController, TelemetryStore]:
    registry = DeviceRegistry.from_records(
        home_id="home-01",
        records=[
            {
                "device_id": "living-room-01",
                "room": "客厅",
                "voice_token_hash": hash_token("living-token"),
            }
        ],
    )
    telemetry = TelemetryStore(registry=registry, stale_seconds=15)
    home = HomeController(
        layout=HomeLayout.default(home_id="home-01", registry=registry),
        telemetry=telemetry,
    )
    return home, telemetry


def command(
    handler: HomeCommandHandler,
    text: str,
    *,
    last_appliance_id: str | None = None,
):
    return handler.handle(
        text,
        current_device_id="living-room-01",
        last_appliance_id=last_appliance_id,
        now=fixed_now(),
    )


def test_voice_command_turns_on_room_light() -> None:
    home, _ = create_home()
    handler = HomeCommandHandler(home)

    result = command(handler, "打开客厅灯")

    assert result is not None
    assert result.text == "已打开客厅灯。"
    assert result.last_appliance_id == "living_light"
    states = {item["appliance_id"]: item["on"] for item in home.snapshot()["appliances"]}
    assert states["living_light"] is True


def test_follow_up_pronoun_controls_last_appliance() -> None:
    home, _ = create_home()
    handler = HomeCommandHandler(home)

    first = command(handler, "把主卧空调打开")
    assert first is not None
    assert first.text == "已打开主卧空调。"

    second = command(
        handler,
        "把它关掉",
        last_appliance_id=first.last_appliance_id,
    )
    assert second is not None
    assert second.text == "已关闭主卧空调。"
    assert second.last_appliance_id == "master_ac"


def test_command_without_room_uses_current_device_room() -> None:
    home, _ = create_home()
    handler = HomeCommandHandler(home)

    result = command(handler, "打开灯")

    assert result is not None
    assert result.text == "已打开客厅灯。"


def test_unknown_room_does_not_fall_back_to_current_room() -> None:
    home, _ = create_home()
    handler = HomeCommandHandler(home)

    result = command(handler, "打开厨房灯")

    assert result is not None
    assert result.text == "没有找到这个房间。"
    states = {item["appliance_id"]: item["on"] for item in home.snapshot()["appliances"]}
    assert states["living_light"] is False


def test_missing_air_conditioner_in_second_bedroom() -> None:
    home, _ = create_home()
    handler = HomeCommandHandler(home)

    result = command(handler, "打开次卧空调")

    assert result is not None
    assert result.text == "次卧没有可控空调。"


def test_vacuum_start_and_stop_voice_commands() -> None:
    home, _ = create_home()
    handler = HomeCommandHandler(home)

    started = command(handler, "启动扫地机器人")
    assert started is not None
    assert started.text == "已打开扫地机器人。"
    assert started.last_appliance_id == "robot_vacuum"

    status = command(handler, "扫地机器人状态")
    assert status is not None
    assert status.text == "扫地机器人现在打开着。"

    stopped = command(handler, "停止扫地")
    assert stopped is not None
    assert stopped.text == "已关闭扫地机器人。"


def test_purifier_start_stop_and_status_voice_commands() -> None:
    home, _ = create_home()
    handler = HomeCommandHandler(home)

    started = command(handler, "打开空气净化器")
    assert started is not None
    assert started.text == "已打开空气净化器。"
    assert started.last_appliance_id == "air_purifier"

    status = command(handler, "空气净化器状态")
    assert status is not None
    assert status.text == "空气净化器现在打开着。"

    stopped = command(handler, "停止净化")
    assert stopped is not None
    assert stopped.text == "已关闭空气净化器。"


def test_status_queries_and_listing() -> None:
    home, _ = create_home()
    handler = HomeCommandHandler(home)
    command(handler, "打开客厅灯")
    command(handler, "打开主卧空调")

    status = command(handler, "客厅灯开着吗")
    assert status is not None
    assert status.text == "客厅灯现在打开着。"

    listing = command(handler, "现在哪些设备开着")
    assert listing is not None
    assert "客厅灯" in listing.text
    assert "主卧空调" in listing.text


def test_non_command_question_is_not_handled() -> None:
    home, _ = create_home()
    handler = HomeCommandHandler(home)

    assert command(handler, "客厅有人吗") is None


async def test_conversation_uses_command_handler_and_keeps_last_appliance() -> None:
    home, telemetry = create_home()
    chat = FakeChat()
    conversation = ConversationService(
        chat=chat,
        weather=FakeWeather(),
        telemetry=telemetry,
        registry=telemetry.registry,
        home=home,
        now=fixed_now,
    )

    opened = await conversation.answer(
        "打开客厅灯",
        history=[],
        device_id="living-room-01",
    )
    assert opened.text == "已打开客厅灯。"
    assert opened.last_appliance_id == "living_light"
    assert chat.calls == 0

    closed = await conversation.answer(
        "关掉它",
        history=opened.history,
        device_id="living-room-01",
        last_appliance_id=opened.last_appliance_id,
    )
    assert closed.text == "已关闭客厅灯。"

    chat_result = await conversation.answer(
        "你好",
        history=closed.history,
        device_id="living-room-01",
        last_appliance_id=closed.last_appliance_id,
    )
    assert chat_result.text == "普通闲聊回答。"
    assert chat.calls == 1
    assert "客厅灯" in chat.messages[-1]["content"]
