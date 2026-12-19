from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_caddy_routes_private_navidrome_under_music_path() -> None:
    caddyfile = (ROOT / "deploy" / "Caddyfile").read_text(encoding="utf-8")

    assert "@music path /music /music/*" in caddyfile
    assert "reverse_proxy 127.0.0.1:4533" in caddyfile


def test_navidrome_install_is_private_and_uses_music_directory() -> None:
    script = (ROOT / "deploy" / "install-navidrome.sh").read_text(
        encoding="utf-8"
    )

    assert "ND_ADDRESS=127.0.0.1" in script
    assert "ND_PORT=4533" in script
    assert "ND_BASEURL=/music" in script
    assert "ND_MUSICFOLDER=$music_root" in script
    assert "SupplementaryGroups=xiaobei" in script
    assert "xiaobei-navidrome-password.txt" in script


def test_demo_music_generator_has_no_third_party_samples() -> None:
    generator = (ROOT / "tools" / "generate_demo_music.py").read_text(
        encoding="utf-8"
    )

    assert "Original procedural music" in generator
    assert "random.Random(track[\"seed\"])" in generator
    assert "http://" not in generator
    assert "https://" not in generator
