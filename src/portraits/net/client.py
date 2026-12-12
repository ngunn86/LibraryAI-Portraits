"""The one outbound HTTP client: allowlist, User-Agent, pacing, retries, cache, record, replay."""

from __future__ import annotations

import base64
import hashlib
import ipaddress
import json
import os
import re
import tempfile
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit

import httpx

from portraits.config import SECRET_NAMES, Env, Settings, paths, user_agent

MODES = ("live", "record", "replay")
MAX_REDIRECTS = 5
REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
# GET retries after a 429, a 5xx or a CAPTCHA page (SRC-09); the settings have no key for it
MAX_RETRIES = 4
BACKOFF_BASE_S = 2.0
BACKOFF_MAX_S = 300.0
TIMEOUT_S = 60.0
# the model servers (the local ones on loopback, and OpenRouter) get longer: a 31B vision model
# reading five 1,600 px images, or a 2K cloud image, can take minutes (Neon 4.3)
MODEL_TIMEOUT_S = 300.0
MODEL_HOSTS = frozenset({"openrouter.ai"})

# host -> pacing group in settings' sources.pacing (SRC-09)
SOURCE_GROUPS: dict[str, str] = {
    "www.wikidata.org": "wikimedia",
    "commons.wikimedia.org": "wikimedia",
    "upload.wikimedia.org": "wikimedia",
    "thumb.wikimedia.org": "wikimedia",
    "www.loc.gov": "loc",
    "loc.gov": "loc",
    "id.loc.gov": "loc",
    "tile.loc.gov": "loc_media",
    "api.wellcomecollection.org": "wellcome",
    "iiif.wellcomecollection.org": "wellcome",
}

# how long a source's successful GET is served from the cache; other hosts (GitHub, the
# library's outbox, the model servers) are never cached, since their answers must be fresh
CACHE_SECONDS: dict[str, float] = {
    "wikimedia": 7 * 86400.0,
    "loc": 7 * 86400.0,
    "loc_media": 7 * 86400.0,
    "wellcome": 7 * 86400.0,
}

# never written to a recording or the cache
_DROPPED_HEADERS = frozenset(
    {"authorization", "proxy-authorization", "cookie", "set-cookie", "www-authenticate"}
)


class HostNotAllowedError(Exception):
    """A URL whose host isn't on SRC-01's allowlist; refused before anything leaves."""


class NoRecordingError(Exception):
    """Replay mode has no recorded response for this URL."""


class TooManyRedirectsError(Exception):
    """More than MAX_REDIRECTS redirects."""


class HttpStatusError(Exception):
    """`get_json` or `post_json` got an answer that isn't 2xx; `.status` holds it."""

    def __init__(self, url: str, status: int) -> None:
        super().__init__(f"{url} answered HTTP {status}")
        self.url = url
        self.status = status


class Clock(Protocol):
    def sleep(self, seconds: float) -> None: ...
    def monotonic(self) -> float: ...
    def time(self) -> float: ...
    def now(self) -> datetime: ...


class _SystemClock:
    def sleep(self, seconds: float) -> None:
        if seconds > 0:
            time.sleep(seconds)

    def monotonic(self) -> float:
        return time.monotonic()

    def time(self) -> float:
        return time.time()

    def now(self) -> datetime:
        return datetime.now(UTC)


@dataclass(frozen=True)
class Response:
    url: str
    status: int
    headers: httpx.Headers
    body: bytes

    def json(self) -> Any:
        return json.loads(self.body)

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", "replace")

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300


# --- URLs -----------------------------------------------------------------------------------


def normalise_url(url: str) -> str:
    """Scheme and host in lower case, path as is, query parameters decoded and sorted."""
    parts = urlsplit(str(url))
    query = sorted(parse_qsl(parts.query, keep_blank_values=True))
    out = f"{parts.scheme.lower()}://{parts.netloc.lower()}{parts.path or '/'}"
    return out + (f"?{urlencode(query)}" if query else "")


def _url_key(url: str) -> str:
    return hashlib.sha256(normalise_url(url).encode("utf-8")).hexdigest()


def _is_loopback(host: str) -> bool:
    """A loopback address, or one that reaches this machine (`localhost.`, `0.0.0.0`)."""
    host = host.lower().rstrip(".")
    if host == "localhost":
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return address.is_loopback or address.is_unspecified


def _host_port(url: str) -> tuple[str, int, str]:
    parts = urlsplit(str(url))
    host = (parts.hostname or "").lower()
    try:
        port = parts.port
    except ValueError:
        raise HostNotAllowedError(f"{host or url} has a malformed port") from None
    if port is None:
        port = 443 if parts.scheme.lower() == "https" else 80
    return host, port, parts.scheme.lower()


def _parse_url(url: str) -> httpx.URL:
    """httpx's own reading of a URL (the parser that sends it), refusing anything parsers might
    read differently: a backslash or a control character, a scheme other than http or https, no
    host, a user name or password, a port outside 1-65535. Raises HostNotAllowedError, whose
    message never shows the URL's credentials or path."""
    raw = str(url)
    if "\\" in raw or any(c < " " or c == "\x7f" for c in raw):
        raise HostNotAllowedError("a URL with a backslash or a control character is refused")
    try:
        parsed = httpx.URL(raw)
    except (httpx.InvalidURL, ValueError, TypeError):
        raise HostNotAllowedError("not a valid URL (a malformed host or port?)") from None
    host = parsed.host.lower()
    if parsed.scheme.lower() not in ("http", "https") or not host:
        raise HostNotAllowedError(f"{host or 'a URL'}: only http and https URLs with a host")
    if parsed.userinfo:
        raise HostNotAllowedError(f"{host}: a URL carrying credentials is refused")
    if parsed.port is not None and not 1 <= parsed.port <= 65535:
        raise HostNotAllowedError(f"{host}: port {parsed.port} is out of range (1-65535)")
    return parsed


def check_endpoint_url(url: str, *, loopback: bool) -> httpx.URL:
    """The start-up check of an endpoint setting (config.py, models/client.py), by the rules
    the client applies when it sends (SRC-01, IN-10).

    `loopback=True` (a local model server): the host is a loopback address, http or https, any
    valid port. `loopback=False` (an outside host): https on port 443, never a loopback
    address. Returns httpx's reading of the URL; raises HostNotAllowedError otherwise."""
    parsed = _parse_url(url)
    host = parsed.host.lower()
    if loopback:
        if not _is_loopback(host):
            raise HostNotAllowedError(f"{host} is not a loopback address")
        return parsed
    if _is_loopback(host):
        raise HostNotAllowedError(f"{host} is a local address, not an outside host")
    if parsed.scheme.lower() != "https":
        raise HostNotAllowedError(f"{host} is reached only over https")
    if parsed.port not in (None, 443):
        raise HostNotAllowedError(f"{host} is reached only on port 443, not {parsed.port}")
    return parsed


class _Allowlist:
    """SRC-01's hosts, read from settings once."""

    def __init__(self, settings: Settings, env: Env) -> None:
        self.hosts = {h.lower() for h in settings.value("sources.allowed_hosts")}
        library = urlsplit(settings.value("library.api_base")).hostname
        if library:
            self.hosts.add(library.lower())
        if settings.value("models.cloud.enabled") and env.has("OPENROUTER_API_KEY"):
            self.hosts.add("openrouter.ai")
        self.loopback: set[tuple[str, int]] = set()
        for name in ("models.local.endpoint", "models.comfyui.endpoint"):
            host, port, _ = _host_port(settings.value(name))
            self.loopback.add((host, port))

    def check(self, url: str) -> str:
        """Return the URL's host, or raise HostNotAllowedError naming it.

        The URL is read with httpx's own parser, the one that sends it, so the host checked is
        the host reached; anything parsers might read differently is refused outright."""
        parsed = _parse_url(url)
        host = parsed.host.lower()
        scheme = parsed.scheme.lower()
        port = parsed.port
        if _is_loopback(host):
            if port is None:
                port = 443 if scheme == "https" else 80
            if (host, port) not in self.loopback:
                raise HostNotAllowedError(f"{host}:{port} is not a local model endpoint")
        elif host not in self.hosts:
            raise HostNotAllowedError(f"{host} is not on the allowlist (SRC-01)")
        elif scheme != "https":
            raise HostNotAllowedError(f"{host} is reached only over https")
        elif port not in (None, 443):
            raise HostNotAllowedError(f"{host} is reached only on port 443, not {port}")
        return host


def _timeout_for(host: str) -> float:
    """A model server's timeout (loopback or OpenRouter), or a source's."""
    return MODEL_TIMEOUT_S if _is_loopback(host) or host in MODEL_HOSTS else TIMEOUT_S


# --- pacing ---------------------------------------------------------------------------------


class _Pacer:
    """One source: at most `max_in_flight` requests at once, starts at least `interval` apart,
    and no start before `not_before` (pushed back by a 429 or a 5xx)."""

    def __init__(self, interval: float, max_in_flight: int | None) -> None:
        self.interval = interval
        self.slots = threading.BoundedSemaphore(max_in_flight) if max_in_flight else None
        self.lock = threading.Lock()
        self.next_start = float("-inf")

    def acquire(self, clock: Clock) -> None:
        if self.slots is not None:
            self.slots.acquire()
        try:
            with self.lock:
                wait = self.next_start - clock.monotonic()
                if wait > 0:
                    clock.sleep(wait)
                self.next_start = clock.monotonic() + self.interval
        except BaseException:  # an interrupted wait never keeps the slot (R2-13)
            self.release()
            raise

    def release(self) -> None:
        if self.slots is not None:
            self.slots.release()

    def push_back(self, clock: Clock, seconds: float) -> None:
        with self.lock:
            self.next_start = max(self.next_start, clock.monotonic() + seconds)


# --- stored responses (recordings and the cache share one form) -----------------------------


def _clean_headers(headers: Mapping[str, str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for name, value in headers.items():
        lname = name.lower()
        if lname in _DROPPED_HEADERS:
            continue
        if "authorization" in value.lower():  # e.g. "Vary: Accept, Authorization"
            kept = [v for v in value.split(",") if "authorization" not in v.lower()]
            if not kept:
                continue
            value = ",".join(kept).strip()
        out[lname] = value
    return out


def _to_doc(url: str, resp: Response, secrets: list[str]) -> dict:
    headers = _clean_headers(resp.headers)
    body = resp.body
    for secret in secrets:
        body = body.replace(secret.encode("utf-8"), b"[redacted]")
        headers = {k: v.replace(secret, "[redacted]") for k, v in headers.items()}
    doc: dict[str, Any] = {"url": url, "status": resp.status, "headers": headers}
    if resp.url != url:
        doc["final_url"] = resp.url
    try:
        doc["body"] = body.decode("utf-8")
    except UnicodeDecodeError:
        doc["body_b64"] = base64.b64encode(body).decode("ascii")
    return doc


def _from_doc(doc: Mapping) -> Response:
    if "json" in doc:
        body = json.dumps(doc["json"], ensure_ascii=False).encode("utf-8")
    elif "body_b64" in doc:
        body = base64.b64decode(doc["body_b64"])
    else:
        body = str(doc.get("body", "")).encode("utf-8")
    return Response(
        url=str(doc.get("final_url") or doc["url"]),
        status=int(doc["status"]),
        headers=httpx.Headers(dict(doc.get("headers") or {})),
        body=body,
    )


def _write_json(path: Path, doc: Mapping) -> None:
    """Write whole or not at all: a temp file of its own (two fetches of one URL may write at
    once, R2-14), renamed into place."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(doc, indent=1, ensure_ascii=False) + "\n"
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _record_name(url: str) -> str:
    parts = urlsplit(url)
    slug = re.sub(r"[^a-z0-9]+", "-", f"{parts.hostname or ''}{parts.path}".lower()).strip("-")
    return f"{slug[:60]}-{_url_key(url)[:12]}.json"


# --- the client -----------------------------------------------------------------------------


def _is_captcha(resp: Response) -> bool:
    ctype = resp.headers.get("content-type", "").lower()
    return "text/html" in ctype and b"captcha" in resp.body.lower()


def is_failed_answer(resp: Response) -> bool:
    """A 429, a 5xx or a CAPTCHA page: retried, and never cached or recorded."""
    return resp.status == 429 or resp.status >= 500 or _is_captcha(resp)


_should_retry = is_failed_answer


class HttpClient:
    """Every outbound call goes through one of these (SRC-01, SRC-09, RUN-06)."""

    def __init__(
        self,
        settings: Settings,
        env: Env,
        *,
        mode: str,
        fixture_dir: Path | None,
        transport: httpx.BaseTransport | None,
        clock: Clock,
        cache_dir: Path,
    ) -> None:
        if mode not in MODES:
            raise ValueError(f"mode must be one of {MODES}, not {mode!r}")
        if mode != "live" and fixture_dir is None:
            raise ValueError(f"{mode} mode needs a fixture_dir")
        self.mode = mode
        self.clock = clock
        self.cache_dir = Path(cache_dir)
        self.record_dir = Path(fixture_dir) / "recorded" if fixture_dir is not None else None
        self._allow = _Allowlist(settings, env)
        self._comfyui = _host_port(settings.value("models.comfyui.endpoint"))[:2]
        self._agent = user_agent(settings, env)
        self._secrets = [env.get(n) for n in SECRET_NAMES if env.get(n)]
        self._pacing = settings.value("sources.pacing")
        self._pacers: dict[str, _Pacer] = {}
        self._pacers_lock = threading.Lock()
        self._replay: dict[str, dict] | None = None
        self._transport = transport
        self._client: httpx.Client | None = None
        self._clients_lock = threading.Lock()

    # -- public ------------------------------------------------------------------------------

    def get(
        self, url: str, *, headers: Mapping[str, str] | None = None, cache: bool = True
    ) -> Response:
        """GET `url`; `cache=False` neither reads nor writes the cache (full originals, F-11)."""
        host = self._allow.check(url)
        if self.mode == "replay":
            return self._replayed(url)
        lifetime = 0.0 if self.mode == "record" else CACHE_SECONDS.get(self._group(host), 0.0)
        if not cache:
            lifetime = 0.0
        if lifetime > 0:
            cached = self._cached(url, lifetime)
            if cached is not None:
                return cached
        resp = self._get_following(url, headers)
        secrets = self._secrets + self._header_secrets(headers)
        if lifetime > 0 and resp.ok and not _is_captcha(resp):
            self._store(self.cache_dir / f"{_url_key(url)}.json", url, resp, secrets)
        if self.mode == "record" and not is_failed_answer(resp):
            assert self.record_dir is not None
            _write_json(self.record_dir / _record_name(url), _to_doc(url, resp, secrets))
        return resp

    def get_json(self, url: str, *, headers: Mapping[str, str] | None = None) -> Any:
        resp = self.get(url, headers=headers)
        if not resp.ok:
            raise HttpStatusError(resp.url, resp.status)
        if _is_captcha(resp):  # still a CAPTCHA page after the retries (SRC-09)
            raise HttpStatusError(url, resp.status)
        try:
            return resp.json()
        except ValueError:
            if "text/html" in resp.headers.get("content-type", "").lower():
                raise HttpStatusError(url, resp.status) from None  # an HTML page, not an answer
            raise

    def post_json(self, url: str, body: Any, *, headers: Mapping[str, str] | None = None) -> Any:
        """Send once: never cached, never retried, redirects not followed."""
        host = self._allow.check(url)
        if self.mode == "replay":
            raise NoRecordingError(f"replay mode records no POST: {url}")
        content = json.dumps(body).encode("utf-8")
        sent = {"content-type": "application/json", **dict(headers or {})}
        resp = self._send("POST", url, host, sent, content)
        if not resp.ok:
            raise HttpStatusError(url, resp.status)
        return resp.json()

    def post_file(
        self,
        url: str,
        files: Mapping[str, Any],
        data: Mapping[str, str] | None = None,
        *,
        headers: Mapping[str, str] | None = None,
    ) -> Any:
        """One multipart/form-data POST (httpx's `files`, `data`), only to ComfyUI's endpoint
        (F-19's edit fallback); sent once, like `post_json`. Returns the answer's JSON."""
        host = self._allow.check(url)
        if _host_port(url)[:2] != self._comfyui:
            raise HostNotAllowedError(f"{host}: files are uploaded only to models.comfyui.endpoint")
        if self.mode == "replay":
            raise NoRecordingError(f"replay mode records no POST: {url}")
        form = httpx.Request("POST", url, files=dict(files), data=dict(data or {}))
        sent = {**dict(headers or {}), "content-type": form.headers["content-type"]}
        resp = self._send("POST", url, host, sent, form.read())
        if not resp.ok:
            raise HttpStatusError(url, resp.status)
        return resp.json()

    def close(self) -> None:
        with self._clients_lock:
            if self._client is not None:
                self._client.close()
                self._client = None

    # -- GET with redirects and retries -------------------------------------------------------

    def _get_following(self, url: str, headers: Mapping[str, str] | None) -> Response:
        current = url
        sent = dict(headers or {})
        redirects = 0
        while True:
            host = self._allow.check(current)
            resp = self._get_retrying(current, host, sent)
            location = resp.headers.get("location")
            if resp.status not in REDIRECT_STATUSES or not location:
                return resp
            if redirects >= MAX_REDIRECTS:
                raise TooManyRedirectsError(f"more than {MAX_REDIRECTS} redirects from {url}")
            redirects += 1
            target = urljoin(current, location)
            target_host = self._allow.check(target)
            if _is_loopback(target_host) and not _is_loopback(host):
                # the model servers are on the allowlist for direct calls only
                raise HostNotAllowedError(
                    f"{target_host}: a redirect from {host} to a local address is refused"
                )
            if target_host != host:  # credentials and cookies never follow to another host
                sent = {k: v for k, v in sent.items() if k.lower() not in _DROPPED_HEADERS}
            current = target

    def _get_retrying(self, url: str, host: str, headers: Mapping[str, str]) -> Response:
        attempt = 0
        while True:
            resp = self._send("GET", url, host, headers, None)
            if not _should_retry(resp) or attempt >= MAX_RETRIES:
                return resp
            wait = self._retry_after(resp)
            if wait is None:
                wait = min(BACKOFF_BASE_S * 2**attempt, BACKOFF_MAX_S)
            self._pacer(host).push_back(self.clock, wait)
            attempt += 1

    def _retry_after(self, resp: Response) -> float | None:
        value = resp.headers.get("retry-after", "").strip()
        if not value:
            return None
        if value.isdigit():
            return min(float(value), 3600.0)
        try:
            when = parsedate_to_datetime(value)
        except (TypeError, ValueError):
            return None
        if when.tzinfo is None:
            when = when.replace(tzinfo=UTC)
        return min(max(when.timestamp() - self.clock.time(), 0.0), 3600.0)

    def _send(
        self, method: str, url: str, host: str, headers: Mapping[str, str], content: bytes | None
    ) -> Response:
        sent = {k: v for k, v in headers.items() if k.lower() != "user-agent"}
        sent["User-Agent"] = self._agent
        pacer = self._pacer(host)
        pacer.acquire(self.clock)
        try:
            r = self._http().request(
                method, httpx.URL(url), headers=sent, content=content, timeout=_timeout_for(host)
            )
        finally:
            pacer.release()
        return Response(url=url, status=r.status_code, headers=r.headers, body=r.content)

    # -- helpers ------------------------------------------------------------------------------

    def _group(self, host: str) -> str:
        return SOURCE_GROUPS.get(host, f"host:{host}")

    def _pacer(self, host: str) -> _Pacer:
        group = self._group(host)
        with self._pacers_lock:
            pacer = self._pacers.get(group)
            if pacer is None:
                rule = self._pacing.get(group)
                if rule is None:
                    pacer = _Pacer(0.0, None)
                else:
                    pacer = _Pacer(float(rule["min_interval_s"]), int(rule["max_in_flight"]))
                self._pacers[group] = pacer
            return pacer

    def _http(self) -> httpx.Client:
        # never a proxy or credentials from the environment (HTTPS_PROXY, ALL_PROXY, ~/.netrc):
        # they'd send requests to hosts off the allowlist (SRC-01)
        with self._clients_lock:
            if self._client is None:
                self._client = httpx.Client(
                    transport=self._transport,
                    follow_redirects=False,
                    timeout=TIMEOUT_S,
                    trust_env=False,
                )
            return self._client

    def _header_secrets(self, headers: Mapping[str, str] | None) -> list[str]:
        out = []
        for name, value in (headers or {}).items():
            if name.lower() in _DROPPED_HEADERS and value:
                out.append(value)
                # "Bearer <token>", "a=1; session=<token>": each long piece, and a cookie's value
                for piece in re.split(r"[\s;,]+", value):
                    out.extend(p for p in (piece, piece.partition("=")[2]) if len(p) >= 8)
        return out

    def _cached(self, url: str, lifetime: float) -> Response | None:
        path = self.cache_dir / f"{_url_key(url)}.json"
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if normalise_url(doc.get("url", "")) != normalise_url(url):
            return None
        if self.clock.time() - float(doc.get("fetched_at", 0)) > lifetime:
            return None
        return _from_doc(doc)

    def _store(self, path: Path, url: str, resp: Response, secrets: list[str]) -> None:
        """A cache entry: the answer with the secrets file's and the caller's header secrets
        masked, as record mode masks them (R2-14)."""
        doc = _to_doc(url, resp, secrets)
        doc["fetched_at"] = self.clock.time()
        _write_json(path, doc)

    def _replayed(self, url: str) -> Response:
        if self._replay is None:
            table: dict[str, dict] = {}
            folder = self.record_dir
            if folder is not None and folder.is_dir():
                for path in sorted(folder.glob("*.json")):
                    doc = json.loads(path.read_text(encoding="utf-8"))
                    table[normalise_url(doc["url"])] = doc
            self._replay = table
        doc = self._replay.get(normalise_url(url))
        if doc is None:
            raise NoRecordingError(f"no recorded response for {url}")
        resp = _from_doc(doc)
        return resp if "final_url" in doc else Response(url, resp.status, resp.headers, resp.body)


def make_http_client(
    settings: Settings,
    env: Env,
    *,
    mode: str = "live",
    fixture_dir: Path | None = None,
    transport: httpx.BaseTransport | None = None,
    clock: Clock | None = None,
    cache_dir: Path | None = None,
) -> HttpClient:
    """The client every card uses; the cache defaults to `<work>/http-cache/`."""
    if cache_dir is None:
        cache_dir = paths(settings).work_dir / "http-cache"
    return HttpClient(
        settings,
        env,
        mode=mode,
        fixture_dir=fixture_dir,
        transport=transport,
        clock=clock or _SystemClock(),
        cache_dir=cache_dir,
    )
