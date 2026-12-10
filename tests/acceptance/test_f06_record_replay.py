"""F-06 acceptance tests: recording, replay and `python -m portraits.net.record` (RUN-06).

The client's shapes are fixed in tests/acceptance/test_f06_allowlist.py's docstring. Added here:
- `make_http_client(..., mode="record", fixture_dir=D, transport=T)` fetches through `T` (or the
  network) and saves each GET's response in `D / "recorded"`, one or more files per response
  holding its URL, status, headers and body (the file format is the builder's). No saved file
  holds an `Authorization` header (the word "authorization" appears in no saved file, any case)
  or the token that was sent in it.
- `mode="replay", fixture_dir=D` serves those responses from `D / "recorded"` with no network and
  without touching any transport it's given: the same `.status`, `.headers` (the recorded ones)
  and `.body` bytes, and `.url`. Responses are matched on the normalised URL: scheme and host in
  lower case, query parameters sorted. A URL with no recording raises `NoRecordingError` whose
  message contains the URL. Replay writes nothing in `D`. The allowlist still applies.
- `python -m portraits.net.record F-NN`, run from the repository's root (paths are relative to
  the working directory), reads `tests/fixtures/fNN/record.json` (a JSON list of URL strings, or
  an object whose `urls` is that list; this test uses the object form), fetches each URL through
  the client in record mode with F-51's settings and secrets (so `USER_AGENT_CONTACT` from the
  secrets file or the environment, and `PORTRAITS_LOCAL_SETTINGS`), and saves the responses in
  `tests/fixtures/fNN/recorded/`, in the form replay reads. With no `record.json` it exits
  non-zero, naming the file it looked for, and writes nothing.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

from portraits.net.client import HostNotAllowedError, NoRecordingError, make_http_client


def _helpers():
    name = "f06_helpers"
    if name in sys.modules:
        return sys.modules[name]
    path = Path(__file__).resolve().parents[1] / "fixtures" / "f06" / "f06_helpers.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


h = _helpers()

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + bytes(range(256)) + b"\x00\xff" * 64


def _files(folder: Path) -> dict[str, bytes]:
    if not folder.exists():
        return {}
    return {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def _refuse(request):
    raise AssertionError(f"replay reached the transport for {request.url}")


def _record(tmp_path, monkeypatch, respond, urls, headers=None):
    settings, env = h.make_env_and_settings(tmp_path, monkeypatch)
    fixture_dir = tmp_path / "fixtures" / "f99"
    rec = h.Recorder(respond, h.FakeClock())
    recorder = make_http_client(
        settings,
        env,
        mode="record",
        fixture_dir=fixture_dir,
        transport=rec.transport,
        clock=h.FakeClock(),
        cache_dir=tmp_path / "cache-record",
    )
    originals = [recorder.get(u, headers=headers) for u in urls]
    replayer = make_http_client(
        settings,
        env,
        mode="replay",
        fixture_dir=fixture_dir,
        transport=httpx.MockTransport(_refuse),
        clock=h.FakeClock(),
        cache_dir=tmp_path / "cache-replay",
    )
    return fixture_dir, rec, originals, replayer


def test_f06_record_mode_saves_each_response_and_replay_serves_it_back_unchanged(
    tmp_path, monkeypatch
):
    def respond(request):
        if request.url.host == "upload.wikimedia.org":
            return httpx.Response(
                200, headers={"content-type": "image/png", "x-f06-mark": "png"}, content=PNG_BYTES
            )
        return h.json_response({"id": "Q1"}, headers={"x-f06-mark": "json"})

    urls = [
        "https://www.wikidata.org/wiki/Special:EntityData/Q1.json",
        "https://upload.wikimedia.org/wikipedia/commons/a/a1/Example.png",
    ]
    fixture_dir, rec, originals, replayer = _record(tmp_path, monkeypatch, respond, urls)
    assert rec.count == 2
    saved = _files(fixture_dir / "recorded")
    assert saved, "record mode saved nothing under recorded/"

    for url, original in zip(urls, originals, strict=True):
        served = replayer.get(url)
        assert served.status == original.status == 200
        assert served.body == original.body
        assert served.url == url
        assert h.header(served, "content-type") == h.header(original, "content-type")
        assert h.header(served, "x-f06-mark") == h.header(original, "x-f06-mark")
    assert replayer.get(urls[1]).body == PNG_BYTES
    assert replayer.get_json(urls[0]) == {"id": "Q1"}
    # Replay wrote nothing.
    assert _files(fixture_dir / "recorded") == saved


def test_f06_replay_matches_on_the_normalised_url(tmp_path, monkeypatch):
    recorded_as = "HTTPS://WWW.WikiData.ORG/w/api.php?format=json&action=wbgetentities&ids=Q1"
    fixture_dir, _, _, replayer = _record(
        tmp_path, monkeypatch, lambda r: h.json_response({"id": "Q1"}), [recorded_as]
    )
    served = replayer.get(
        "https://www.wikidata.org/w/api.php?action=wbgetentities&format=json&ids=Q1"
    )
    assert served.status == 200
    assert served.body == b'{"id": "Q1"}'


def test_f06_a_request_with_no_recording_raises_no_recording_error_naming_the_url(
    tmp_path, monkeypatch
):
    fixture_dir, _, _, replayer = _record(
        tmp_path,
        monkeypatch,
        lambda r: h.json_response({"id": "Q1"}),
        ["https://www.wikidata.org/wiki/Special:EntityData/Q1.json"],
    )
    before = _files(fixture_dir)
    missing = "https://www.wikidata.org/wiki/Special:EntityData/Q999.json"
    with pytest.raises(NoRecordingError) as caught:
        replayer.get(missing)
    assert missing in str(caught.value)
    # The allowlist still applies in replay.
    with pytest.raises(HostNotAllowedError):
        replayer.get("https://example.com/")
    assert _files(fixture_dir) == before


def test_f06_replay_needs_no_network(tmp_path, monkeypatch):
    # Replay without any transport: the offline guard would refuse a connection.
    url = "https://www.loc.gov/item/2004672085/?fo=json"
    fixture_dir, _, _, _ = _record(
        tmp_path, monkeypatch, lambda r: h.json_response({"item": 1}), [url]
    )
    settings, env = h.make_env_and_settings(tmp_path, monkeypatch)
    replayer = make_http_client(
        settings,
        env,
        mode="replay",
        fixture_dir=fixture_dir,
        clock=h.FakeClock(),
        cache_dir=tmp_path / "cache-replay-2",
    )
    assert replayer.get(url).body == b'{"item": 1}'


def test_f06_no_saved_file_holds_an_authorization_header_or_a_token(tmp_path, monkeypatch):
    token = "_".join(["github", "pat", "f06", "stand", "in", "0123456789abcdef"])
    sent = []

    def respond(request):
        sent.append(request.headers.get("authorization"))
        return h.json_response(
            {"name": "authors.csv", "content": "bmFtZQo=", "encoding": "base64"},
            headers={"etag": '"f06"'},
        )

    url = "https://api.github.com/repos/owner/library-pipeline/contents/collection/authors.csv"
    fixture_dir, _, _, replayer = _record(
        tmp_path, monkeypatch, respond, [url], headers={"Authorization": f"Bearer {token}"}
    )
    assert sent == [f"Bearer {token}"], "the Authorization header wasn't sent"
    saved = _files(fixture_dir)
    assert saved
    for name, data in saved.items():
        assert token.encode() not in data, name
        assert b"authorization" not in data.lower(), name
    assert json.loads(replayer.get(url).body)["name"] == "authors.csv"


def _record_cli_env(tmp_path: Path, extra: dict[str, str]) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if "proxy" not in k.lower()}
    env.update(extra)
    return env


def test_f06_the_record_command_names_a_missing_record_file(tmp_path):
    env = _record_cli_env(tmp_path, {"USER_AGENT_CONTACT": h.CONTACT})
    before = _files(tmp_path)
    result = subprocess.run(
        [sys.executable, "-m", "portraits.net.record", "F-99"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode != 0
    out = result.stdout + result.stderr
    assert "record.json" in out and "f99" in out, out
    assert "No module named" not in out, out
    assert _files(tmp_path) == before


@pytest.mark.loopback
def test_f06_the_record_command_records_a_cards_urls_for_replay(tmp_path, monkeypatch):
    with h.StandInModelServer() as server:
        base = f"http://127.0.0.1:{server.port}/v1"
        settings, env = h.make_env_and_settings(tmp_path, monkeypatch, model_endpoint=base)
        card_dir = tmp_path / "tests" / "fixtures" / "f98"
        card_dir.mkdir(parents=True)
        url = f"{base}/models"
        (card_dir / "record.json").write_text(json.dumps({"urls": [url]}), encoding="utf-8")

        cli_env = _record_cli_env(tmp_path, {"USER_AGENT_CONTACT": h.CONTACT})
        result = subprocess.run(
            [sys.executable, "-m", "portraits.net.record", "F-98"],
            cwd=tmp_path,
            env=cli_env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        assert [s[:2] for s in server.seen] == [("GET", "/v1/models")]
        agent = {k.lower(): v for k, v in server.seen[0][2].items()}.get("user-agent", "")
        assert h.CONTACT in agent
        assert _files(card_dir / "recorded"), "nothing saved under recorded/"

    # The server is gone; replay serves the recording.
    replayer = make_http_client(
        settings,
        env,
        mode="replay",
        fixture_dir=card_dir,
        transport=httpx.MockTransport(_refuse),
        clock=h.FakeClock(),
        cache_dir=tmp_path / "cache-replay",
    )
    assert replayer.get_json(url)["data"][0]["id"] == "stand-in-model"
