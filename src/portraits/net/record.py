"""`python -m portraits.net.record F-NN`: record the URLs in a card's record.json for replay."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from portraits.config import ENV_NAMES, ConfigError, Env, load_settings, read_env
from portraits.net.client import (
    HostNotAllowedError,
    TooManyRedirectsError,
    is_failed_answer,
    make_http_client,
)


def card_dir(card: str) -> Path:
    """`F-08` -> `tests/fixtures/f08`, relative to the working directory."""
    slug = card.strip().lower().replace("-", "")
    return Path("tests") / "fixtures" / slug


def read_urls(path: Path) -> list[str]:
    data = json.loads(path.read_text(encoding="utf-8"))
    urls = data.get("urls") if isinstance(data, dict) else data
    if not isinstance(urls, list) or not all(isinstance(u, str) for u in urls):
        raise ValueError(f"{path} must be a list of URLs, or an object whose urls is one")
    return urls


def _env() -> Env:
    """The secrets file, with USER_AGENT_CONTACT also taken from the environment (O-10)."""
    env = read_env()
    values = {name: env.get(name) for name in ENV_NAMES if env.get(name)}
    contact = os.environ.get("USER_AGENT_CONTACT")
    if contact and "USER_AGENT_CONTACT" not in values:
        values["USER_AGENT_CONTACT"] = contact
    return Env(values)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage: python -m portraits.net.record F-NN", file=sys.stderr)
        return 2
    folder = card_dir(args[0])
    record_file = folder / "record.json"
    if not record_file.is_file():
        print(f"no record.json: looked for {record_file}", file=sys.stderr)
        return 2
    try:
        urls = read_urls(record_file)
        client = make_http_client(load_settings(), _env(), mode="record", fixture_dir=folder)
    except (ConfigError, ValueError) as e:
        print(f"can't record: {e}", file=sys.stderr)
        return 2

    failed = 0
    try:
        for url in urls:
            try:
                resp = client.get(url)
            except (HostNotAllowedError, TooManyRedirectsError) as e:
                failed += 1
                print(f"refused: {url}: {e}", file=sys.stderr)
                continue
            except Exception as e:  # noqa: BLE001 - a network failure skips only its URL
                failed += 1
                print(f"failed: {url}: {type(e).__name__}", file=sys.stderr)
                continue
            if is_failed_answer(resp):  # a 429, 5xx or CAPTCHA after the last retry
                failed += 1
                print(f"not recorded: {url}: HTTP {resp.status}", file=sys.stderr)
                continue
            print(f"{resp.status} {url}")
    finally:
        client.close()
    print(f"recorded {len(urls) - failed} of {len(urls)} in {folder / 'recorded'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
