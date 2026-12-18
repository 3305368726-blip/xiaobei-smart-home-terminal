from __future__ import annotations

import asyncio
import json
import logging
from datetime import UTC, datetime

from app.config import Settings
from app.home import HomeController
from app.telemetry import TelemetryError, TelemetryStore

LOGGER = logging.getLogger("xiaobei.mqtt")
LIVING_LIGHT_ID = "living_light"
LIVING_ROOM_ID = "living_room"
COMMAND_PUBLISH_INTERVAL_SECONDS = 0.2


def living_light_command(home: HomeController) -> tuple[str, bytes] | None:
    room = next(
        (item for item in home.rooms() if item.room_id == LIVING_ROOM_ID),
        None,
    )
    if room is None or room.device_id is None:
        return None
    snapshot = home.snapshot()
    appliance = next(
        (
            item
            for item in snapshot["appliances"]
            if item["appliance_id"] == LIVING_LIGHT_ID
        ),
        None,
    )
    if appliance is None:
        return None
    payload = json.dumps(
        {
            "schema": 1,
            "appliance_id": LIVING_LIGHT_ID,
            "on": bool(appliance["on"]),
        },
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    topic = (
        f"xiaobei/v1/homes/{home.layout.home_id}/devices/"
        f"{room.device_id}/commands"
    )
    return topic, payload


async def run_mqtt_subscriber(settings: Settings, store: TelemetryStore) -> None:
    from aiomqtt import Client, MqttError

    telemetry_topic = (
        f"xiaobei/v1/homes/{settings.home_id}/devices/+/telemetry"
    )
    availability_topic = (
        f"xiaobei/v1/homes/{settings.home_id}/devices/+/availability"
    )
    while True:
        try:
            async with Client(
                hostname=settings.mqtt_host,
                port=settings.mqtt_port,
                username=settings.mqtt_gateway_username,
                password=settings.mqtt_gateway_password,
                identifier="xiaobei-gateway-subscriber",
                keepalive=30,
            ) as client:
                await client.subscribe(telemetry_topic, qos=1)
                await client.subscribe(availability_topic, qos=1)
                LOGGER.info("subscriber_connected")
                async for message in client.messages:
                    try:
                        store.handle_message(
                            str(message.topic),
                            message.payload,
                            now=datetime.now(UTC),
                        )
                    except TelemetryError as exc:
                        LOGGER.warning(
                            "telemetry_rejected topic=%s code=%s",
                            message.topic,
                            str(exc),
                        )
        except asyncio.CancelledError:
            raise
        except MqttError as exc:
            LOGGER.warning("subscriber_disconnected code=%s", type(exc).__name__)
            await asyncio.sleep(5)


async def run_mqtt_command_publisher(
    settings: Settings,
    home: HomeController,
) -> None:
    from aiomqtt import Client, MqttError

    while True:
        try:
            async with Client(
                hostname=settings.mqtt_host,
                port=settings.mqtt_port,
                username=settings.mqtt_gateway_username,
                password=settings.mqtt_gateway_password,
                identifier="xiaobei-gateway-commands",
                keepalive=30,
            ) as client:
                LOGGER.info("command_publisher_connected")
                last_command: tuple[str, bytes] | None = None
                while True:
                    command = living_light_command(home)
                    if command is not None and command != last_command:
                        topic, payload = command
                        await client.publish(
                            topic,
                            payload=payload,
                            qos=1,
                            retain=True,
                        )
                        last_command = command
                        state = json.loads(payload)["on"]
                        LOGGER.info(
                            "living_light_command_published on=%s",
                            str(state).lower(),
                        )
                    await asyncio.sleep(COMMAND_PUBLISH_INTERVAL_SECONDS)
        except asyncio.CancelledError:
            raise
        except MqttError as exc:
            LOGGER.warning("command_publisher_disconnected code=%s", type(exc).__name__)
            await asyncio.sleep(5)
