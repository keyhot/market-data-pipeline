"""The one-shot YouTube consent script: it moved from scripts/ to
stream/broadcast/ (restructure P3), one directory deeper, so its anchor for the
repo's `.env` is pinned here. No browser, no network: it stops at the missing
client id."""

from pathlib import Path

from stream.broadcast import oauth_setup

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_it_reads_the_env_file_at_the_repo_root_and_stops_without_a_client_id(
    monkeypatch, capsys
):
    seen = []
    monkeypatch.setattr(oauth_setup, "_load_env_file", seen.append)
    monkeypatch.delenv("YOUTUBE_OAUTH_CLIENT_ID", raising=False)
    monkeypatch.delenv("YOUTUBE_OAUTH_CLIENT_SECRET", raising=False)

    assert oauth_setup.main() == 2

    assert seen == [REPO_ROOT / ".env"]
    assert "YOUTUBE_OAUTH_CLIENT_ID" in capsys.readouterr().err
