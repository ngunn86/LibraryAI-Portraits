"""F-06 builder's unit tests: URL normalising, saved headers, redirects with credentials."""

from __future__ import annotations

import json

import httpx

from portraits.config import Env, load_settings
from portraits.net.client import _clean_headers, make_http_client, normalise_url


class _Clock:
    def __init__(self):
        self.t = 0.0

    def sleep(self, s):
        self.t += max(s, 0)

    def monotonic(self):
        return self.t

    def time(self):
        return 1_800_000_000.0 + self.t

    def now(self):  # pragma: no cover - unused here
        raise NotImplementedError


def test_f06_normalise_url_lowercases_scheme_and_host_and_sorts_decoded_query():
    a = normalise_url("HTTPS://WWW.Wikidata.org/w/api.php?ids=Q1%7CQ2&action=x")
    b = normalise_url("https://www.wikidata.org/w/api.php?action=x&ids=Q1|Q2")
    assert a == b
    assert normalise_url("https://loc.gov") == "https://loc.gov/"


def test_f06_saved_headers_drop_credentials_and_authorization_in_vary():
    word = "Author" + "ization"
    out = _clean_headers(
        {"Set-Cookie": "a=b", "Vary": f"Accept, {word}, Cookie", "X-Ok": "1", word: "x"}
    )
    assert out == {"vary": "Accept, Cookie", "x-ok": "1"}


def test_f06_credentials_do_not_follow_a_redirect_to_another_host(tmp_path):
    seen = []

    def respond(request):
        seen.append((request.url.host, request.headers.get("authorization")))
        if request.url.host == "api.github.com":
            return httpx.Response(302, headers={"location": "https://www.loc.gov/x"})
        return httpx.Response(200, content=b"ok")

    client = make_http_client(
        load_settings(),
        Env.for_tests(),
        transport=httpx.MockTransport(respond),
        clock=_Clock(),
        cache_dir=tmp_path / "c",
    )
    resp = client.get("https://api.github.com/a", headers={"Authorization": "Bearer t-123456789"})
    assert resp.status == 200 and resp.url == "https://www.loc.gov/x"
    assert seen == [("api.github.com", "Bearer t-123456789"), ("www.loc.gov", None)]


def test_f06_github_and_the_library_are_never_cached(tmp_path):
    calls = []
    client = make_http_client(
        load_settings(),
        Env.for_tests(),
        transport=httpx.MockTransport(lambda r: calls.append(1) or httpx.Response(200)),
        clock=_Clock(),
        cache_dir=tmp_path / "c",
    )
    for _ in range(2):
        client.get("https://api.github.com/repos/o/r/contents/x")
        client.get("https://library.newthoughtnexus.net/api/portraits/outbox")
    assert len(calls) == 4
    assert not (tmp_path / "c").exists()


def test_f06_replay_reads_hand_made_json_recordings(tmp_path):
    rec = tmp_path / "recorded"
    rec.mkdir()
    doc = {
        "url": "https://www.wikidata.org/w/api.php?b=2&a=1",
        "status": 200,
        "headers": {"content-type": "application/json"},
        "json": {"ok": True},
    }
    (rec / "x.json").write_text(json.dumps(doc), encoding="utf-8")
    client = make_http_client(
        load_settings(),
        Env.for_tests(),
        mode="replay",
        fixture_dir=tmp_path,
        clock=_Clock(),
        cache_dir=tmp_path / "c",
    )
    assert client.get_json("https://www.wikidata.org/w/api.php?a=1&b=2") == {"ok": True}


def test_f06_a_retry_after_date_is_honoured(tmp_path):
    clock = _Clock()
    answers = [
        httpx.Response(503, headers={"retry-after": "Fri, 15 Jan 2027 08:01:00 GMT"}),
        httpx.Response(200),
    ]
    start = 1_800_000_000.0  # 2027-01-15 08:00:00 UTC
    times = []

    def respond(request):
        times.append(clock.monotonic())
        return answers.pop(0)

    client = make_http_client(
        load_settings(),
        Env.for_tests(),
        transport=httpx.MockTransport(respond),
        clock=clock,
        cache_dir=tmp_path / "c",
    )
    assert client.get("https://www.wikidata.org/x").status == 200
    assert abs((times[1] - times[0]) - 60.0) < 1e-6, (start, times)


def test_f06_record_mode_never_saves_a_failed_answer(tmp_path):
    client = make_http_client(
        load_settings(),
        Env.for_tests(),
        mode="record",
        fixture_dir=tmp_path,
        transport=httpx.MockTransport(lambda r: httpx.Response(503)),
        clock=_Clock(),
        cache_dir=tmp_path / "c",
    )
    assert client.get("https://www.wikidata.org/x").status == 503
    assert not (tmp_path / "recorded").exists() or not any((tmp_path / "recorded").iterdir())


def test_f06_the_record_command_counts_a_failed_answer_as_failed(tmp_path, monkeypatch):
    from portraits.net import record

    card = tmp_path / "tests" / "fixtures" / "f97"
    card.mkdir(parents=True)
    (card / "record.json").write_text(json.dumps(["https://www.wikidata.org/x"]))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("USER_AGENT_CONTACT", "f06-unit@example.invalid")
    real = record.make_http_client

    def fake(settings, env, **kw):
        return real(
            settings,
            env,
            transport=httpx.MockTransport(lambda r: httpx.Response(429)),
            clock=_Clock(),
            **kw,
        )

    monkeypatch.setattr(record, "make_http_client", fake)
    assert record.main(["F-97"]) == 1
    assert not (card / "recorded").exists() or not any((card / "recorded").iterdir())


def test_f06_remote_hosts_are_reached_only_over_https(tmp_path):
    import pytest

    from portraits.net.client import HostNotAllowedError

    client = make_http_client(
        load_settings(),
        Env.for_tests(),
        transport=httpx.MockTransport(lambda r: httpx.Response(200)),
        clock=_Clock(),
        cache_dir=tmp_path / "c",
    )
    with pytest.raises(HostNotAllowedError) as caught:
        client.get("http://www.loc.gov/pictures/item/1/")
    assert "www.loc.gov" in str(caught.value)
