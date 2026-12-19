from pathlib import Path

ROOT = Path(__file__).parents[2]


def test_install_script_installs_chinese_display_font() -> None:
    install_script = (ROOT / "deploy" / "install.sh").read_text(encoding="utf-8")

    assert "fonts-noto-cjk" in install_script
    assert "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc" in install_script
    assert "Install fonts-noto-cjk before starting Xiaobei." in install_script


def test_environment_example_documents_display_and_music_settings() -> None:
    example = (ROOT / "deploy" / "xiaobei.env.example").read_text(encoding="utf-8")

    assert (
        "XIAOBEI_DISPLAY_FONT_PATH=/usr/share/fonts/opentype/noto/"
        "NotoSansCJK-Regular.ttc"
    ) in example
    assert "XIAOBEI_DISPLAY_MAX_PAGES=4" in example
    assert "XIAOBEI_MUSIC_ENABLED=1" in example
    assert "XIAOBEI_MUSIC_DIR=/opt/xiaobei/music" in example
    assert "XIAOBEI_FFMPEG_BINARY=/usr/bin/ffmpeg" in example


def test_release_versions_stay_aligned() -> None:
    pyproject = (ROOT / "server" / "pyproject.toml").read_text(encoding="utf-8")
    main_py = (ROOT / "server" / "app" / "main.py").read_text(encoding="utf-8")
    firmware = (ROOT / "firmware" / "main" / "voice_session.c").read_text(
        encoding="utf-8"
    )

    assert 'version = "0.9.8"' in pyproject
    assert 'version="0.9.8"' in main_py
    assert 'fw_version\\":\\"0.9.8' in firmware
