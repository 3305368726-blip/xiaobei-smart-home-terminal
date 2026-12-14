from pathlib import Path


MAIN = Path(__file__).parents[1] / "main"


def test_speaker_diagnostic_is_available_from_serial_console() -> None:
    audio_h = (MAIN / "audio.h").read_text(encoding="utf-8")
    provisioning_c = (MAIN / "provisioning.c").read_text(encoding="utf-8")

    assert "audio_speaker_self_test" in audio_h
    assert 'strcmp(command, "speaker")' in provisioning_c
    assert "audio_speaker_self_test()" in provisioning_c


def test_button_and_microphone_diagnostics_are_available() -> None:
    audio_h = (MAIN / "audio.h").read_text(encoding="utf-8")
    provisioning_c = (MAIN / "provisioning.c").read_text(encoding="utf-8")

    assert "audio_microphone_test(" in audio_h
    assert 'strcmp(command, "button")' in provisioning_c
    assert 'strcmp(command, "buttonwatch")' in provisioning_c
    assert 'strcmp(command, "mic")' in provisioning_c
    assert 'strcmp(command, "streamtest")' in provisioning_c
    assert "audio_microphone_test(" in provisioning_c


def test_microphone_buffers_do_not_consume_task_stack() -> None:
    audio_c = (MAIN / "audio.c").read_text(encoding="utf-8")

    assert "static int32_t s_mic_raw[320 * 2];" in audio_c
    assert "static int16_t s_mic_mono[320];" in audio_c
    assert "int32_t raw[320 * 2];" not in audio_c
    assert "int16_t mono[320];" not in audio_c


def test_speaker_stream_handles_fragmented_pcm() -> None:
    audio_c = (MAIN / "audio.c").read_text(encoding="utf-8")
    audio_h = (MAIN / "audio.h").read_text(encoding="utf-8")
    voice_c = (MAIN / "voice_session.c").read_text(encoding="utf-8")

    assert "audio_speaker_stream_start" in audio_h
    assert "s_tx_has_partial" in audio_c
    assert "(len % sizeof(int16_t)) != 0" not in audio_c
    assert "audio_speaker_stream_start();" in voice_c


def test_speaker_stream_is_disabled_when_idle() -> None:
    audio_c = (MAIN / "audio.c").read_text(encoding="utf-8")
    audio_h = (MAIN / "audio.h").read_text(encoding="utf-8")
    voice_c = (MAIN / "voice_session.c").read_text(encoding="utf-8")

    assert "audio_speaker_stream_finish" in audio_h
    assert "i2s_channel_disable(s_tx_handle)" in audio_c
    assert "audio_speaker_stream_finish();" in voice_c
