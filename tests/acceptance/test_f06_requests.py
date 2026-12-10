"""F-06 acceptance tests: User-Agent, redirects, pacing, retries and the cache (SRC-09, RUN-06).

The shapes are fixed in tests/acceptance/test_f06_allowlist.py's docstring. Added here:
- **User-Agent:** every request (redirect hops included) carries one User-Agent naming the app
  (it contains "portraits", any case), its version (`portraits.__version__`) and the contact
  from `USER_AGENT_CONTACT`.
- **Redirects** (301, 302, 303, 307, 308) are followed by the client itself, each target checked
  against the allowlist first: up to 5 are followed; the sixth raises `TooManyRedirectsError`
  without requesting its target; one to a host off the list raises `HostNotAllowedError` naming
  it, without requesting it. The final `Response.url` is the last URL fetched.
- **Pacing** waits only through `clock.sleep`: `www.loc.gov` calls start at least 3 s apart
  (and at most 4 s, so evenly, not in bursts); Wikimedia (`www.wikidata.org`,
  `commons.wikimedia.org`, `upload.wikimedia.org`) and Wellcome (`api.wellcomecollection.org`,
  `iiif.wellcomecollection.org`) are each one source with one request in flight at a time,
  across threads sharing one client.
- **Retries** (GET): a 429, a 503 (any 5xx) and a CAPTCHA page (an HTML answer, Content-Type
  `text/html`, whose body mentions a CAPTCHA, any case; sample in
  tests/fixtures/f06/captcha.html) are retried after a wait through `clock.sleep`, honouring a
  `Retry-After` in seconds, up to the settings' limit (between 1 and 9 retries). Once the limit is
  reached `get` returns the last response as it is (its status kept); such answers are never
  cached. A 404 is returned at once, not retried. `get` raises only the three errors (and
  transport errors).
- **Cache:** a successful GET is stored under `cache_dir` (by default `<work>/http-cache/`, the
  work folder being F-51's `paths(...).work_dir`, set in tests by `PORTRAITS_WORK`), and an
  identical GET within the source's cache lifetime is served from it, also by a new client on
  the same folder (a resumed run). `post_json` is never cached and never retried once sent.
"""

from __future__ import annotations

import importlib.util
import json
import sys
import threading
from pathlib import Path

import httpx
import pytest

import portraits
from portraits.net.client import HostNotAllowedError, TooManyRedirectsError, make_http_client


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

CAPTCHA = (Path(__file__).resolve().parents[1] / "fixtures" / "f06" / "captcha.html").read_bytes()


def _client(tmp_path, monkeypatch, respond, **settings_kw):
    settings, env = h.make_env_and_settings(tmp_path, monkeypatch, **settings_kw)
    clock = h.FakeClock()
    rec = h.Recorder(respond, clock)
    client = make_http_client(
        settings, env, transport=rec.transport, clock=clock, cache_dir=tmp_path / "cache"
    )
    return client, rec, clock


# --- User-Agent ---------------------------------------------------------------------------


def test_f06_every_request_carries_the_user_agent_from_settings(tmp_path, monkeypatch):
    def respond(request):
        if request.url.path == "/wiki/Special:FilePath/A.jpg":
            return httpx.Response(302, headers={"location": "https://upload.wikimedia.org/a.jpg"})
        return h.json_response({"ok": True})

    client, rec, _ = _client(tmp_path, monkeypatch, respond, cloud=True)
    client.get("https://www.wikidata.org/wiki/Special:EntityData/Q1.json")
    client.get_json("https://www.loc.gov/pictures/search/?q=fillmore&fo=json")
    h.run_with_limit(
        lambda: client.get("https://commons.wikimedia.org/wiki/Special:FilePath/A.jpg")
    )
    client.post_json("https://openrouter.ai/api/v1/chat/completions", {"model": "m"})

    assert rec.count == 5  # four calls, one of them redirected
    agents = {r.headers.get("user-agent") for r in rec.requests}
    assert len(agents) == 1, agents
    agent = agents.pop()
    assert agent, "no User-Agent sent"
    assert "portraits" in agent.lower()
    assert portraits.__version__ in agent
    assert h.CONTACT in agent
    assert "python-httpx" not in agent.lower()


# --- redirects ----------------------------------------------------------------------------


def _chain(redirects: int):
    hosts = ["www.wikidata.org", "commons.wikimedia.org", "upload.wikimedia.org", "www.loc.gov"]

    def url(i):
        return f"https://{hosts[i % len(hosts)]}/r/{i}"

    def respond(request):
        i = int(request.url.path.rsplit("/", 1)[1])
        if i < redirects:
            status = [302, 301, 307, 308, 303][i % 5]
            return httpx.Response(status, headers={"location": url(i + 1)})
        return h.json_response({"done": i})

    return url, respond


def test_f06_redirects_to_allowed_hosts_are_followed_up_to_five(tmp_path, monkeypatch):
    url, respond = _chain(5)
    client, rec, _ = _client(tmp_path, monkeypatch, respond)
    resp = h.run_with_limit(lambda: client.get(url(0)))
    assert resp.status == 200
    assert resp.body.startswith(b'{"done": 5')
    assert resp.url == url(5)
    assert rec.urls == [url(i) for i in range(6)]


def test_f06_a_sixth_redirect_raises_too_many_redirects(tmp_path, monkeypatch):
    url, respond = _chain(6)
    client, rec, _ = _client(tmp_path, monkeypatch, respond)
    with pytest.raises(TooManyRedirectsError):
        h.run_with_limit(lambda: client.get(url(0)))
    assert rec.urls == [url(i) for i in range(6)]
    assert url(6) not in rec.urls


def test_f06_a_redirect_to_a_host_off_the_list_is_refused_naming_it(tmp_path, monkeypatch):
    def respond(request):
        if request.url.host == "commons.wikimedia.org":
            return httpx.Response(302, headers={"location": "https://evil.example.net/A.jpg"})
        return h.json_response({"should": "never be reached"})

    client, rec, _ = _client(tmp_path, monkeypatch, respond)
    with pytest.raises(HostNotAllowedError) as caught:
        h.run_with_limit(
            lambda: client.get("https://commons.wikimedia.org/wiki/Special:FilePath/A.jpg")
        )
    assert "evil.example.net" in str(caught.value)
    assert rec.urls == ["https://commons.wikimedia.org/wiki/Special:FilePath/A.jpg"]


# --- pacing -------------------------------------------------------------------------------


def test_f06_loc_calls_are_spaced_evenly_one_every_3_seconds(tmp_path, monkeypatch):
    client, rec, clock = _client(tmp_path, monkeypatch, lambda r: h.json_response({"ok": True}))
    for i in range(30):
        assert client.get(f"https://www.loc.gov/pictures/search/?q=teacher&sp={i}").status == 200
    assert rec.count == 30
    assert rec.times[-1] - rec.times[0] >= 87 - 1e-6
    gaps = [b - a for a, b in zip(rec.times, rec.times[1:], strict=False)]
    assert min(gaps) >= 3 - 1e-6, gaps
    assert max(gaps) <= 4, gaps
    assert clock.elapsed >= 87 - 1e-6


@pytest.mark.parametrize(
    "first,second",
    [
        (
            "https://www.wikidata.org/wiki/Special:EntityData/Q1.json",
            "https://commons.wikimedia.org/w/api.php?action=query&titles=File:A.jpg",
        ),
        (
            "https://api.wellcomecollection.org/catalogue/v2/images?query=a",
            "https://iiif.wellcomecollection.org/image/b1/info.json",
        ),
    ],
    ids=["wikimedia", "wellcome"],
)
def test_f06_wikimedia_and_wellcome_calls_are_made_one_at_a_time_even_from_two_threads(
    tmp_path, monkeypatch, first, second
):
    lock = threading.Lock()
    state = {"in_flight": 0, "max": 0, "entered": 0}
    second_entered = threading.Event()

    def respond(request):
        with lock:
            state["in_flight"] += 1
            state["max"] = max(state["max"], state["in_flight"])
            state["entered"] += 1
            me = state["entered"]
            if me >= 2:
                second_entered.set()
        if me == 1:
            # Hold the first request open: if the client let the second one through now, it
            # would enter while this one is in flight.
            second_entered.wait(timeout=1.0)
        with lock:
            state["in_flight"] -= 1
        return h.json_response({"n": me})

    client, rec, _ = _client(tmp_path, monkeypatch, respond)
    errors: list[BaseException] = []

    def call(url):
        try:
            client.get(url)
        except BaseException as e:  # noqa: BLE001 - reported below
            errors.append(e)

    a = threading.Thread(target=call, args=(first,), daemon=True)
    b = threading.Thread(target=call, args=(second,), daemon=True)
    a.start()
    assert h.wait_for(lambda: state["entered"] >= 1), "first request never reached the transport"
    b.start()
    a.join(20)
    b.join(20)
    assert not a.is_alive() and not b.is_alive(), "requests did not finish (a deadlock?)"
    assert errors == []
    assert rec.count == 2
    assert state["max"] == 1, "two requests to one source were in flight at once"


# --- retries ------------------------------------------------------------------------------


def _sequence(*responses):
    """Answer with each response in turn; the last one repeats."""
    answers = list(responses)
    lock = threading.Lock()

    def respond(request):
        with lock:
            return answers.pop(0) if len(answers) > 1 else answers[0]

    return respond


@pytest.mark.parametrize("status", [429, 503])
def test_f06_a_429_and_a_503_back_off_and_retry(tmp_path, monkeypatch, status):
    respond = _sequence(
        httpx.Response(status), httpx.Response(status), h.json_response({"ok": True})
    )
    client, rec, clock = _client(tmp_path, monkeypatch, respond)
    resp = client.get("https://www.wikidata.org/w/api.php?action=wbgetentities&ids=Q1")
    assert resp.status == 200
    assert rec.count == 3
    gaps = [b - a for a, b in zip(rec.times, rec.times[1:], strict=False)]
    assert all(g > 0 for g in gaps), f"retried without backing off: {gaps}"


def test_f06_a_retry_after_is_honoured(tmp_path, monkeypatch):
    respond = _sequence(
        httpx.Response(429, headers={"retry-after": "120"}), h.json_response({"ok": True})
    )
    client, rec, _ = _client(tmp_path, monkeypatch, respond)
    resp = client.get("https://commons.wikimedia.org/w/api.php?action=query&list=search")
    assert resp.status == 200
    assert rec.count == 2
    assert rec.times[1] - rec.times[0] >= 120 - 1e-6


def test_f06_an_html_captcha_page_backs_off_and_retries(tmp_path, monkeypatch):
    captcha = httpx.Response(
        200, headers={"content-type": "text/html; charset=utf-8"}, content=CAPTCHA
    )
    respond = _sequence(captcha, h.json_response({"ok": True}))
    client, rec, _ = _client(tmp_path, monkeypatch, respond)
    url = "https://www.loc.gov/item/2004672085/?fo=json"
    resp = client.get(url)
    assert resp.status == 200
    assert resp.body == b'{"ok": true}'
    assert rec.count == 2
    assert rec.times[1] > rec.times[0]
    # What was cached is the real answer, never the CAPTCHA page.
    again = client.get(url)
    assert again.body == b'{"ok": true}'
    assert rec.count == 2


def test_f06_retries_stop_at_the_limit_and_the_failure_is_not_cached(tmp_path, monkeypatch):
    client, rec, clock = _client(tmp_path, monkeypatch, lambda r: httpx.Response(503))
    url = "https://api.wellcomecollection.org/catalogue/v2/images?query=fillmore"
    resp = client.get(url)
    assert resp.status == 503
    tries = rec.count
    assert 2 <= tries <= 10, tries
    assert clock.elapsed > 0
    client.get(url)
    assert rec.count > tries, "a failed answer was served from the cache"


def test_f06_a_404_is_not_retried(tmp_path, monkeypatch):
    client, rec, _ = _client(tmp_path, monkeypatch, lambda r: httpx.Response(404))
    resp = client.get("https://www.wikidata.org/wiki/Special:EntityData/Q0.json")
    assert resp.status == 404
    assert rec.count == 1


# --- cache --------------------------------------------------------------------------------


def test_f06_a_second_identical_get_is_served_from_the_cache(tmp_path, monkeypatch):
    calls = {"n": 0}

    def respond(request):
        calls["n"] += 1
        return h.json_response({"call": calls["n"]})

    settings, env = h.make_env_and_settings(tmp_path, monkeypatch)
    clock = h.FakeClock()
    rec = h.Recorder(respond, clock)
    cache = tmp_path / "cache"
    client = make_http_client(settings, env, transport=rec.transport, clock=clock, cache_dir=cache)
    url = "https://www.wikidata.org/wiki/Special:EntityData/Q5.json"

    first = client.get(url)
    clock.advance(60)
    second = client.get(url)
    assert rec.count == 1
    assert second.status == 200 and second.body == first.body == b'{"call": 1}'
    assert client.get_json(url) == {"call": 1}
    assert rec.count == 1

    # A resumed run (a new client on the same folder) doesn't fetch it again.
    again = make_http_client(settings, env, transport=rec.transport, clock=clock, cache_dir=cache)
    assert again.get(url).body == b'{"call": 1}'
    assert rec.count == 1

    # Another URL is fetched.
    client.get("https://www.wikidata.org/wiki/Special:EntityData/Q6.json")
    assert rec.count == 2


def test_f06_the_cache_is_under_the_work_folder_by_default(tmp_path, monkeypatch):
    settings, env = h.make_env_and_settings(tmp_path, monkeypatch)
    clock = h.FakeClock()
    rec = h.Recorder(lambda r: h.json_response({"ok": True}), clock)
    client = make_http_client(settings, env, transport=rec.transport, clock=clock)
    client.get("https://www.wikidata.org/wiki/Special:EntityData/Q7.json")
    client.get("https://www.wikidata.org/wiki/Special:EntityData/Q7.json")
    assert rec.count == 1
    cache = tmp_path / "work" / "http-cache"  # PORTRAITS_WORK is tmp_path/work (conftest)
    assert cache.is_dir()
    assert any(p.is_file() for p in cache.rglob("*"))


def test_f06_post_json_is_never_cached(tmp_path, monkeypatch):
    client, rec, _ = _client(
        tmp_path, monkeypatch, lambda r: h.json_response({"ok": True}), cloud=True
    )
    url = "https://openrouter.ai/api/v1/chat/completions"
    body = {"model": "m", "messages": [{"role": "user", "content": "same"}]}
    assert client.post_json(url, body) == {"ok": True}
    assert client.post_json(url, body) == {"ok": True}
    assert rec.count == 2
    assert rec.requests[0].method == "POST"
    assert json.loads(rec.requests[0].content) == body


@pytest.mark.parametrize("status", [429, 503])
def test_f06_post_json_is_never_retried_once_sent(tmp_path, monkeypatch, status):
    client, rec, _ = _client(tmp_path, monkeypatch, lambda r: httpx.Response(status), cloud=True)
    try:
        client.post_json("https://openrouter.ai/api/v1/chat/completions", {"model": "m"})
    except (HostNotAllowedError, TooManyRedirectsError):
        raise
    except Exception:  # noqa: BLE001 - a failed answer may raise; what matters is one send
        pass
    assert rec.count == 1
