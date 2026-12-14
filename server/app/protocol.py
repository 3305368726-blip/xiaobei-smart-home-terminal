from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

CLIENT_EVENT_TYPES = {
    "hello",
    "utterance_start",
    "utterance_end",
    "utterance_cancel",
    "clear_conversation",
    "greeting_request",
}


class ProtocolError(ValueError):
    pass


@dataclass(frozen=True)
class ClientEvent:
    type: str
    payload: dict[str, Any]


def parse_client_event(raw: str) -> ClientEvent:
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ProtocolError("invalid JSON") from exc
    if not isinstance(payload, dict):
        raise ProtocolError("event must be a JSON object")

    event_type = payload.get("type")
    if event_type not in CLIENT_EVENT_TYPES:
        raise ProtocolError("unknown event")
    if event_type in {"utterance_start", "utterance_end", "utterance_cancel"} and not payload.get(
        "turn_id"
    ):
        raise ProtocolError("turn_id is required")
    return ClientEvent(type=str(event_type), payload=payload)
