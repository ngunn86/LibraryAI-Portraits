"""F-43 acceptance tests: the same-photograph tie-break (PIP-20 step 3 and 4, PIP-22, PIP-24).

For pairs F-42's code layers find unclear, the local vision model is asked whether they are the
same photograph; "unsure" counts as the same (D-50). Covers the card's main example (a canned
"same" groups the pair, its evidence recorded), its failure example (the same pair asked twice,
in either order, must not make a second call) and its five checks, one test each.

Shapes these tests fix (the card names the functions; where it is silent, the plainest choice):

`portraits.models.same_photo_check`:
- A *pair item* is any of the caller's objects with two attributes: `image`, the candidate's
  preview decoded as a NumPy `uint8` array, grey `(H, W)` or RGB `(H, W, 3)` (the same items
  F-42's `group_by_photograph` takes), and `preview_sha256`, the hex SHA-256 of the preview's
  file (PIP-21, the `candidates.preview_sha256` column). Nothing else about them is read.
- `same_photo_check(ctx, a, b) -> SamePhotoVerdict`. It asks the model unconditionally: it is
  called only for pairs F-42 found unclear (by the resolver below), and doesn't repeat the code
  layers.
- `SamePhotoVerdict`, with `verdict` (`"same"`, `"different"` or `"unsure"`, the model's
  answer), `same` (bool: `True` for `"same"` and for `"unsure"`, D-50; `False` for
  `"different"`), `evidence` (list of str, the answer's `evidence`), `differences` (list of
  str, the answer's `differences_that_survive_copying`; `[]` if absent) and `pair` (the two
  preview SHA-256s as a tuple, sorted, so the same in either order).
- `SAME_PHOTO_SCHEMA`: the JSON schema (a dict) of `same_photo.md`'s answer: an object whose
  required `verdict` is one of `same`, `different`, `unsure` and whose required `evidence` is
  a list of strings, with `differences_that_survive_copying` a list of strings.
- `unclear_resolver(ctx)` returns a callable `resolve(a, b) -> bool` (`True` meaning the same
  photograph), the `resolve_unclear` F-42's `group_by_photograph` takes. It calls
  `same_photo_check(ctx, a, b)` and returns the verdict's `same`. It has an attribute
  `verdicts`: a list of every `SamePhotoVerdict` it returned, in the order asked (cached ones
  included), so the caller (F-11) can record each pair's evidence.

How it works (fixed here):
- The model is reached only through `ctx.models.call_json(request)` (F-17's `ModelClient` on the
  workstation; F-17's `stub_model_client` in tests), with one F-17 `ModelRequest`:
  `step="same_photo"`, `prompt_name="same_photo.md"`, `prompt_version="1"` (the prompt's own
  "same_photo v1"), `schema=SAME_PHOTO_SCHEMA`, `images` = the two previews, `note=None`,
  `attempt=0`, no `image_family`, and `text` holding the prompt's text below its `---` line,
  as its *Send:* line says (the header above the line is not sent; as F-57 does).
- **The images (PIP-22):** each preview is reduced by area averaging to at most 800 px on its
  long side, keeping its aspect ratio (within 1 px), never enlarged, and encoded as an 8-bit PNG
  (mode `L` or `RGB`). The two are sent one per item, in either order.
- **The cache:** the verdict is kept in F-04's step cache (`portraits.db.cache`'s `cache_key`,
  `get_cached`, `put_cached`, in `ctx.db`) under a key made from the two preview SHA-256s
  sorted (and whatever else the builder adds that doesn't depend on their order); the stored
  value holds both SHA-256s, the verdict, the evidence and the differences. A pair already
  answered, in either order, from any resolver or context on the same database, makes no call
  and returns the stored verdict, evidence included. F-17's own step cache can't do this (it
  keys on the images in order, and the stub has none).
- Model errors (`ModelUnavailable`, `ModelAnswerInvalid`, ...) are not caught here, and a pair
  that got no answer is not cached.
- The prompt `src/portraits/models/prompts/same_photo.md` is byte-for-byte
  `prototype/prompts/same_photo.md`.

Fixtures: `tests/fixtures/f43/canned_answers.json` (hand-made answers in the prompt's shape);
F-42's `tests/fixtures/f42/doctored.py`, read-only, for the three originals and their copies.
"""

from __future__ import annotations

import functools
import hashlib
import importlib.util
import io
import json
from dataclasses import dataclass
from pathlib import Path

import cv2
import jsonschema
import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "f43"
PROMPT = ROOT / "src" / "portraits" / "models" / "prompts" / "same_photo.md"
PROTOTYPE_PROMPT = ROOT / "prototype" / "prompts" / "same_photo.md"


@functools.lru_cache(maxsize=1)
def _doctored():
    """F-42's fixtures, loaded when first used (read-only)."""
    path = ROOT / "tests" / "fixtures" / "f42" / "doctored.py"
    spec = importlib.util.spec_from_file_location("f42_doctored_for_f43", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@functools.lru_cache(maxsize=1)
def _copies():
    return _doctored().doctored_copies()


def _canned() -> dict:
    return json.loads((FIXTURES / "canned_answers.json").read_text(encoding="utf-8"))


@dataclass(eq=False)
class Item:
    key: str
    image: np.ndarray
    preview_sha256: str


def _item(key: str, image: np.ndarray) -> Item:
    image = np.ascontiguousarray(image)
    digest = hashlib.sha256(key.encode("utf-8") + image.tobytes()).hexdigest()
    return Item(key, image, digest)


def _ctx(answers, db=None):
    """A test context whose model port is F-17's stub, with `answers` for `same_photo`."""
    from portraits.context import make_test_ctx
    from portraits.models.stub import stub_model_client

    stub = stub_model_client({"same_photo": answers} if answers is not None else {})
    parts = {"models": stub}
    if db is not None:
        parts["db"] = db
    return make_test_ctx(**parts), stub


def _decode(png: bytes) -> Image.Image:
    img = Image.open(io.BytesIO(png))
    img.load()
    return img


# Holmes and his blurred copy: 56 inliers in the prototype. With `same_min_inliers` raised to
# 100 and the fingerprint layer off, F-42 calls the pair unclear and asks the resolver.
_MIDDLE = {"same_min_inliers": 100, "diff_max_inliers": 20, "fingerprint_max_bits": -1}


def _holmes_pair() -> tuple[Item, Item]:
    originals, same, _ = _copies()
    return (
        _item("holmes", originals["ernest-holmes"]),
        _item("holmes-blurred", same["ernest-holmes / blurred"][1]),
    )


def _smooth_rgb(width: int, height: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    base = np.stack(
        [xx / width * 200, yy / height * 200, (xx + yy) / (width + height) * 255], axis=-1
    )
    for _ in range(4):  # a few soft blocks, so the picture isn't only a ramp
        x0, y0 = int(rng.integers(0, width // 2)), int(rng.integers(0, height // 2))
        base[y0 : y0 + height // 4, x0 : x0 + width // 4] *= 0.5
    return np.clip(base, 0, 255).astype(np.uint8)


# --- the main example and the first check ---------------------------------------------------


@pytest.mark.parametrize(
    ("answer", "groups"),
    [
        ("same", [["holmes", "holmes-blurred"]]),
        ("different", [["holmes"], ["holmes-blurred"]]),
        ("unsure", [["holmes", "holmes-blurred"]]),
    ],
)
def test_f43_same_groups_the_pair_different_separates_it_and_unsure_groups_it(answer, groups):
    from portraits.imaging.same_photo import group_by_photograph
    from portraits.models.same_photo_check import unclear_resolver

    canned = _canned()[answer]
    ctx, stub = _ctx([canned])
    a, b = _holmes_pair()
    resolve = unclear_resolver(ctx)

    got = group_by_photograph([a, b], resolve, settings=dict(_MIDDLE))

    assert [[m.key for m in g.members] for g in got] == groups
    assert len(stub.requests) == 1
    (verdict,) = resolve.verdicts
    assert verdict.verdict == answer
    assert verdict.same is (answer != "different")


def test_f43_same_photo_check_returns_the_verdict_and_unsure_is_the_same_photograph():
    from portraits.models.same_photo_check import same_photo_check

    a, b = _holmes_pair()
    for answer, same in (("same", True), ("different", False), ("unsure", True)):
        ctx, _ = _ctx([_canned()[answer]])
        verdict = same_photo_check(ctx, a, b)
        assert verdict.verdict == answer
        assert verdict.same is same


# --- the request ----------------------------------------------------------------------------


def test_f43_the_request_is_the_same_photo_step_with_its_prompt_and_schema_forced():
    from portraits.models.same_photo_check import SAME_PHOTO_SCHEMA, same_photo_check

    ctx, stub = _ctx([_canned()["same"]])
    a, b = _holmes_pair()
    same_photo_check(ctx, a, b)

    (request,) = stub.requests
    assert request.step == "same_photo"
    assert request.prompt_name == "same_photo.md"
    assert request.prompt_version == "1"
    assert request.schema == SAME_PHOTO_SCHEMA
    assert len(request.images) == 2
    assert request.note is None
    assert request.attempt == 0
    assert request.image_family is None

    prompt = PROTOTYPE_PROMPT.read_text(encoding="utf-8")
    body = prompt.split("\n---\n", 1)[1].strip()
    assert body in request.text
    assert "Send:" not in request.text  # the header above the line is not sent


def test_f43_the_schema_takes_the_prompts_three_verdicts_and_refuses_anything_else():
    from portraits.models.same_photo_check import SAME_PHOTO_SCHEMA

    for answer in _canned().values():
        if isinstance(answer, dict):
            jsonschema.validate(answer, SAME_PHOTO_SCHEMA)
    bad = [
        {"verdict": "maybe", "evidence": [], "differences_that_survive_copying": []},
        {"verdict": "same", "differences_that_survive_copying": []},  # no evidence
        {"evidence": ["collar"], "differences_that_survive_copying": []},  # no verdict
        {"verdict": "same", "evidence": "collar", "differences_that_survive_copying": []},
    ]
    for answer in bad:
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(answer, SAME_PHOTO_SCHEMA)


def test_f43_the_prompt_file_is_the_prototypes_byte_for_byte():
    assert PROMPT.read_bytes() == PROTOTYPE_PROMPT.read_bytes()


# --- the evidence ---------------------------------------------------------------------------


def test_f43_the_evidence_is_recorded_with_the_pair():
    from portraits.models.same_photo_check import same_photo_check, unclear_resolver

    canned = _canned()["different"]
    ctx, _ = _ctx([canned])
    a, b = _holmes_pair()
    pair = tuple(sorted([a.preview_sha256, b.preview_sha256]))

    resolve = unclear_resolver(ctx)
    assert resolve(a, b) is False
    (verdict,) = resolve.verdicts
    assert verdict.pair == pair
    assert verdict.evidence == canned["evidence"]
    assert verdict.differences == canned["differences_that_survive_copying"]

    # kept in the step cache with both SHA-256s
    stored = [row[0] for row in ctx.db.execute("SELECT value FROM step_cache").fetchall()]
    holding = [
        v
        for v in stored
        if all(s in v for s in pair) and all(e in v for e in canned["evidence"])
    ]
    assert holding, f"no step_cache row holds the pair and its evidence: {stored}"

    # and the stored verdict comes back with its evidence, the pair in the other order
    again = same_photo_check(ctx, b, a)
    assert again.pair == pair
    assert again.verdict == "different"
    assert again.evidence == canned["evidence"]
    assert again.differences == canned["differences_that_survive_copying"]


# --- the cache: the failure example ---------------------------------------------------------


def test_f43_a_pair_is_never_asked_twice_cached_by_both_sha256s_in_either_order():
    from portraits.models.same_photo_check import same_photo_check, unclear_resolver

    ctx, stub = _ctx([_canned()["same"]])
    a, b = _holmes_pair()

    resolve = unclear_resolver(ctx)
    assert resolve(a, b) is True
    assert resolve(b, a) is True
    assert same_photo_check(ctx, a, b).same is True
    assert same_photo_check(ctx, b, a).same is True
    assert len(stub.requests) == 1, "the same pair was asked again"
    assert len(resolve.verdicts) == 2  # cached answers are returned and listed too

    # a new resolver, in a new context on the same database (a resumed run), asks nothing:
    # its stub has no answer for the step, so any call would fail and be recorded
    ctx2, stub2 = _ctx(None, db=ctx.db)
    assert unclear_resolver(ctx2)(b, a) is True
    assert stub2.requests == []

    # a pair with another preview is a new question
    _, same, _ = _copies()
    c = _item("holmes-noisy", same["ernest-holmes / noisy rescan"][1])
    assert unclear_resolver(ctx)(a, c) is True
    assert len(stub.requests) == 2


def test_f43_a_pair_that_got_no_answer_is_not_cached():
    from portraits.models.client import ModelUnavailable
    from portraits.models.same_photo_check import unclear_resolver

    ctx, stub = _ctx([ModelUnavailable("stand-in: not answering"), _canned()["same"]])
    a, b = _holmes_pair()
    before = ctx.db.execute("SELECT COUNT(*) FROM step_cache").fetchone()[0]

    resolve = unclear_resolver(ctx)
    with pytest.raises(ModelUnavailable):
        resolve(a, b)
    assert ctx.db.execute("SELECT COUNT(*) FROM step_cache").fetchone()[0] == before
    assert resolve.verdicts == []

    assert resolve(b, a) is True  # asked again, and answered this time
    assert len(stub.requests) == 2


# --- only unclear pairs reach the model ------------------------------------------------------


def test_f43_only_pairs_between_f42s_thresholds_reach_the_model_clear_pairs_make_no_call():
    from portraits.imaging.same_photo import group_by_photograph
    from portraits.models.same_photo_check import unclear_resolver

    originals, same, _ = _copies()
    items = [_item(t, g) for t, g in originals.items()]
    for name in (
        "charles-fillmore / crop 80%",
        "emilie-cady / mirrored",
        "ernest-holmes / jpeg q25",
        "ernest-holmes / reprinted (dot screen)",
    ):
        items.append(_item(name, same[name][1]))

    # under F-42's own thresholds every pair here is clear: copies same, sittings different
    ctx, stub = _ctx([_canned()["different"]])
    resolve = unclear_resolver(ctx)
    groups = group_by_photograph(items, resolve)
    assert stub.requests == []
    assert resolve.verdicts == []
    assert [g.representative.key for g in groups] == _doctored().EXAMPLES
    assert ctx.db.execute("SELECT COUNT(*) FROM step_cache").fetchone()[0] == 0

    # a pair between the thresholds is the one that reaches it
    a, b = _holmes_pair()
    group_by_photograph([a, b], resolve, settings=dict(_MIDDLE))
    assert len(stub.requests) == 1


# --- the images (PIP-22) --------------------------------------------------------------------


def test_f43_both_images_are_the_candidates_previews_reduced_to_800_px_as_8_bit_pngs():
    from portraits.models.same_photo_check import same_photo_check

    big = _item("big-rgb", _smooth_rgb(1600, 1200, seed=1))  # reduced to 800 x 600
    tall = _item("tall-grey", cv2.cvtColor(_smooth_rgb(600, 900, seed=2), cv2.COLOR_RGB2GRAY))
    small = _item("small-rgb", _smooth_rgb(500, 300, seed=3))  # kept, never enlarged
    want = {
        "big-rgb": (big, (800, 600)),
        "tall-grey": (tall, (533, 800)),
        "small-rgb": (small, (500, 300)),
    }

    for a, b in ((big, tall), (tall, small)):
        ctx, stub = _ctx([_canned()["same"]])
        same_photo_check(ctx, a, b)
        (request,) = stub.requests
        assert len(request.images) == 2
        sent = [_decode(png) for png in request.images]
        for img in sent:
            assert img.format == "PNG"
            assert img.mode in ("L", "RGB"), img.mode  # 8 bits per channel

        # each item's preview is sent once, reduced to at most 800 px on its long side
        matched = set()
        for item in (a, b):
            source, (w, h) = want[item.key][0].image, want[item.key][1]
            candidates = [
                img for img in sent if abs(img.width - w) <= 1 and abs(img.height - h) <= 1
            ]
            assert candidates, f"{item.key}: no {w} x {h} image in {[s.size for s in sent]}"
            img = candidates[0]
            matched.add(id(img))
            grey_sent = np.asarray(img.convert("L"), dtype=np.float32)
            src_grey = source if source.ndim == 2 else cv2.cvtColor(source, cv2.COLOR_RGB2GRAY)
            ref = cv2.resize(src_grey, (img.width, img.height), interpolation=cv2.INTER_AREA)
            assert np.abs(grey_sent - ref.astype(np.float32)).mean() < 4.0, item.key
            assert max(img.size) <= 800
        assert len(matched) == 2
