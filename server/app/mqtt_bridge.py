from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime

from app.config import Settings
from app.telemetry import TelemetryError, TelemetryStore

LOGGER = logging.getLogger("xiaobei.mqtt")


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
