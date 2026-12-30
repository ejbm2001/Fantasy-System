import json
import sys

import pytest

from scripts.upload_flaim_yahoo_snapshot import main


def test_upload_cli_uses_environment_token_and_posts_matching_league(tmp_path, monkeypatch, capsys):
    snapshot_path = tmp_path / "snapshot.json"
    snapshot_path.write_text(json.dumps({"league_id": "131831"}), encoding="utf-8")
    monkeypatch.setenv("DNA_BEARER_TOKEN", "secret-token")
    monkeypatch.setenv("DNA_API_BASE_URL", "http://127.0.0.1:8000")
    monkeypatch.setattr(
        sys,
        "argv",
        ["upload_flaim_yahoo_snapshot.py", "--league-id", "131831", "--snapshot", str(snapshot_path)],
    )
    calls = []

    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {"verification_state": "imported_unverified"}

    def fake_post(url, *, json, headers, timeout, follow_redirects):
        calls.append((url, json, headers, timeout, follow_redirects))
        return Response()

    monkeypatch.setattr("scripts.upload_flaim_yahoo_snapshot.httpx.post", fake_post)
    main()

    assert calls[0][0] == "http://127.0.0.1:8000/v1/yahoo/leagues/131831/flaim-snapshots"
    assert calls[0][1] == {"snapshot": {"league_id": "131831"}}
    assert calls[0][2] == {"Authorization": "Bearer secret-token"}
    assert calls[0][3:] == (20.0, False)
    assert "imported_unverified" in capsys.readouterr().out


def test_upload_cli_rejects_snapshot_for_different_league(tmp_path, monkeypatch):
    snapshot_path = tmp_path / "snapshot.json"
    snapshot_path.write_text(json.dumps({"league_id": "1308208"}), encoding="utf-8")
    monkeypatch.setenv("DNA_BEARER_TOKEN", "secret-token")
    monkeypatch.setattr(
        sys,
        "argv",
        ["upload_flaim_yahoo_snapshot.py", "--league-id", "131831", "--snapshot", str(snapshot_path)],
    )
    monkeypatch.setattr(
        "scripts.upload_flaim_yahoo_snapshot.httpx.post",
        lambda *args, **kwargs: pytest.fail("mismatched league must not be uploaded"),
    )
    with pytest.raises(SystemExit):
        main()
