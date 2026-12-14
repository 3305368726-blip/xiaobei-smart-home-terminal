import pytest

from app.protocol import ProtocolError, parse_client_event


def test_parse_hello_event() -> None:
    event = parse_client_event(
        '{"type":"hello","protocol":1,"device_id":"xiaobei-01","fw_version":"0.1.0"}'
    )

    assert event.type == "hello"
    assert event.payload["protocol"] == 1


def test_reject_unknown_event() -> None:
    with pytest.raises(ProtocolError, match="unknown event"):
        parse_client_event('{"type":"drop_database"}')


def test_reject_malformed_json() -> None:
    with pytest.raises(ProtocolError, match="invalid JSON"):
        parse_client_event("{")


def test_reject_missing_turn_id() -> None:
    with pytest.raises(ProtocolError, match="turn_id"):
        parse_client_event('{"type":"utterance_start"}')


def test_parse_utterance_cancel() -> None:
    event = parse_client_event('{"type":"utterance_cancel","turn_id":"turn-1"}')

    assert event.type == "utterance_cancel"
    assert event.payload["turn_id"] == "turn-1"


def test_parse_greeting_request() -> None:
    event = parse_client_event('{"type":"greeting_request"}')

    assert event.type == "greeting_request"


def test_reject_removed_mothership_event() -> None:
    with pytest.raises(ProtocolError, match="unknown event"):
        parse_client_event('{"type":"mothership_state","left":"open"}')
