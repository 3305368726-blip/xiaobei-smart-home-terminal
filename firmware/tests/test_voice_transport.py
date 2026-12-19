from pathlib import Path


MAIN = Path(__file__).parents[1] / "main"
SDKCONFIG = Path(__file__).parents[1] / "sdkconfig.defaults"


def test_microphone_callback_does_not_block_on_websocket_send() -> None:
    voice = (MAIN / "voice_session.c").read_text(encoding="utf-8")
    callback = voice.split(
        "static void microphone_callback(const uint8_t *pcm, size_t len, void *user_ctx)\n{",
        maxsplit=1,
    )[1].split("static void handle_server_event", maxsplit=1)[0]

    assert "ws_client_send_binary" not in callback
    assert "memcpy(s_turn_pcm + s_turn_bytes, pcm, copy_length)" in callback
    assert "s_turn_active" in callback
    assert "voice_tx_task" in voice
    assert "s_turn_pcm = heap_caps_malloc" in voice


def test_websocket_uses_fast_liveness_without_parallel_tls_access() -> None:
    ws = (MAIN / "ws_client.c").read_text(encoding="utf-8")
    sdkconfig = SDKCONFIG.read_text(encoding="utf-8")

    assert ".ping_interval_sec = 5" in ws
    assert ".pingpong_timeout_sec = 10" in ws
    assert ".keep_alive_enable = true" in ws
    assert ".reconnect_timeout_ms = 3000" in ws
    assert ".task_stack = 8192" in ws
    assert "#define WS_SEND_TIMEOUT_MS 8000" in ws
    assert "CONFIG_ESP_WS_CLIENT_SEPARATE_TX_LOCK=y" not in sdkconfig


def test_audio_stream_buffer_can_hold_a_full_tts_reply() -> None:
    audio = (MAIN / "audio.c").read_text(encoding="utf-8")

    assert "#define AUDIO_PCM_STREAM_BYTES (1024 * 1024)" in audio
    assert "MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT" in audio
    assert "xStreamBufferCreateStatic(" in audio


def test_finish_turn_only_marks_capture_complete_and_defers_network_send() -> None:
    voice = (MAIN / "voice_session.c").read_text(encoding="utf-8")
    finish_turn = voice[
        voice.index("static void finish_turn(void)") : voice.index(
            "static void cancel_turn(void)"
        )
    ]

    assert "ws_client_send_text" not in finish_turn
    assert "s_capture_done = true" in finish_turn
    assert "mark_retry_needed" in voice
    assert "turn_end_retry" in voice
    assert "audio_retry" in voice
    assert "board_set_state(BOARD_STATE_OFFLINE)" in voice


def test_voice_session_times_out_answer_screen_after_playback() -> None:
    voice = (MAIN / "voice_session.c").read_text(encoding="utf-8")
    audio_end = voice.split(
        'strcmp(type->valuestring, "audio_end") == 0',
        maxsplit=1,
    )[1].split(
        'strcmp(type->valuestring, "error") == 0',
        maxsplit=1,
    )[0]

    assert "audio_speaker_stream_finish()" in audio_end
    assert "screen_mode_on_activity_end()" in audio_end
