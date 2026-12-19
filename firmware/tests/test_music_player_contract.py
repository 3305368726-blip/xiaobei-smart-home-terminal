from pathlib import Path


MAIN = Path(__file__).parents[1] / "main"


def test_music_player_is_built_and_streams_https_pcm() -> None:
    cmake = (MAIN / "CMakeLists.txt").read_text(encoding="utf-8")
    music = (MAIN / "music_player.c").read_text(encoding="utf-8")

    assert '"music_player.c"' in cmake
    assert "esp_http_client" in cmake
    assert "esp_http_client_open" in music
    assert "esp_crt_bundle_attach" in music
    assert 'esp_http_client_set_header(client, "Authorization", authorization)' in music
    assert "audio_speaker_enqueue" in music
    assert "audio_speaker_stream_start" in music
    assert "audio_speaker_stream_clear" in music
    assert "audio_speaker_stream_finish" in music


def test_voice_session_handles_music_actions_and_button_interrupt() -> None:
    voice = (MAIN / "voice_session.c").read_text(encoding="utf-8")
    header = (MAIN / "voice_session.h").read_text(encoding="utf-8")
    board = (MAIN / "board.h").read_text(encoding="utf-8")

    assert "VOICE_MUSIC" in header
    assert "BOARD_STATE_MUSIC" in board
    assert 'strcmp(type->valuestring, "music_action")' in voice
    assert "music_player_play(" in voice
    assert "music_player_stop();" in voice
    assert "music_player_wait_stopped" in voice
    assert "music_interrupted_by_button" in voice
    assert "music_finished_callback" in voice


def test_audio_speaker_can_clear_queue_for_music_stop() -> None:
    audio_h = (MAIN / "audio.h").read_text(encoding="utf-8")
    audio_c = (MAIN / "audio.c").read_text(encoding="utf-8")

    assert "void audio_speaker_stream_clear(void);" in audio_h
    assert "void audio_speaker_stream_clear(void)" in audio_c
    assert "xStreamBufferReset(s_pcm_stream)" in audio_c


def test_music_uses_higher_dedicated_gain_and_restores_voice_gain() -> None:
    board_config = (MAIN / "board_config.h").read_text(encoding="utf-8")
    audio_h = (MAIN / "audio.h").read_text(encoding="utf-8")
    audio_c = (MAIN / "audio.c").read_text(encoding="utf-8")
    music = (MAIN / "music_player.c").read_text(encoding="utf-8")

    assert "#define AUDIO_OUTPUT_GAIN_NUM 2" in board_config
    assert "#define AUDIO_MUSIC_GAIN_NUM 4" in board_config
    assert "void audio_speaker_set_music_mode(bool enabled);" in audio_h
    assert "void audio_speaker_set_music_mode(bool enabled)" in audio_c
    assert "audio_speaker_set_music_mode(true)" in music
    assert "audio_speaker_set_music_mode(false)" in music
