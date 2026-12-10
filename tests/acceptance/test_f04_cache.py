"""F-04 acceptance: the step cache (RUN-03).

Shapes this file fixes:

- `portraits.db.cache`:
  - `cache_key(images, step, model, prompt_version, note, attempt, *, route=None) -> str`:
    `images` is a sequence, in order, of image bytes or their SHA-256s (64 lower-case hex
    characters); bytes and their SHA-256 give the same key. `note` is the `try_again` note or
    `None`; `attempt` an int (0 for the first try). `route` (`"local"`, `"cloud"` or `None`) is
    keyword-only: RUN-03, a fixed requirement this card covers, puts the route in the key,
    though the card's signature leaves it out. The key never includes `RECIPE_VERSION` or any
    other setting.
  - `put_cached(conn, key, value)` stores a JSON-serialisable value; `get_cached(conn, key)`
    returns an equal value, or `None` on a miss.
"""

from __future__ import annotations

import hashlib

IMG_A = b"\x89PNG fake image A"
IMG_B = b"\x89PNG fake image B"

BASE = {
    "images": [IMG_A, IMG_B],
    "step": "precheck",
    "model": "qwen3.8-27b",
    "prompt_version": "2",
    "note": None,
    "attempt": 0,
}


def _key(**changes):
    from portraits.db.cache import cache_key

    args = {**BASE, **changes}
    route = args.pop("route", None)
    return cache_key(
        args["images"],
        args["step"],
        args["model"],
        args["prompt_version"],
        args["note"],
        args["attempt"],
        route=route,
    )


def test_f04_the_step_cache_hits_for_the_same_key():
    from portraits.db.cache import get_cached, put_cached
    from portraits.db.store import open_test_db

    conn = open_test_db()
    value = {"verdict": "pass", "face_box": [10, 20, 300, 400], "medium": "photograph"}
    key = _key()
    assert isinstance(key, str) and key
    assert get_cached(conn, key) is None

    put_cached(conn, key, value)
    assert get_cached(conn, _key()) == value

    # Images given as their SHA-256s make the same key.
    shas = [hashlib.sha256(IMG_A).hexdigest(), hashlib.sha256(IMG_B).hexdigest()]
    assert _key(images=shas) == key
    assert get_cached(conn, _key(images=shas)) == value


def test_f04_the_step_cache_misses_when_any_part_of_the_key_changes():
    from portraits.db.cache import get_cached, put_cached
    from portraits.db.store import open_test_db

    conn = open_test_db()
    key = _key()
    put_cached(conn, key, {"verdict": "pass"})

    variants = {
        "an image's SHA-256": _key(images=[IMG_A, IMG_B + b"!"]),
        "the images' order": _key(images=[IMG_B, IMG_A]),
        "an image fewer": _key(images=[IMG_A]),
        "the step": _key(step="draft_check"),
        "the model": _key(model="gemma-4-31b"),
        "the prompt version": _key(prompt_version="3"),
        "the note": _key(note="less grain, please"),
        "the attempt": _key(attempt=2),
        "the route": _key(route="cloud"),
        "a remake (attempt 1)": _key(attempt=1),
        "a try_again without a note (attempt 1)": _key(attempt=1, note=None),
    }
    for what, other in variants.items():
        assert other != key, f"changing {what} kept the same key"
        assert get_cached(conn, other) is None, f"changing {what} still hit the cache"

    # A note and no note differ, and two different notes differ.
    assert _key(note="a", attempt=1) != _key(note="b", attempt=1)


def test_f04_changing_recipe_version_alone_still_hits(monkeypatch):
    import portraits.config
    from portraits.db.cache import get_cached, put_cached
    from portraits.db.store import open_test_db

    conn = open_test_db()
    key = _key()
    put_cached(conn, key, {"verdict": "pass"})

    monkeypatch.setattr(portraits.config, "RECIPE_VERSION", "9.9.9")
    assert _key() == key
    assert get_cached(conn, _key()) == {"verdict": "pass"}
