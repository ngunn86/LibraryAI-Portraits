"""F-19 acceptance, part 1: the route that makes the copy, `make_copy`.

Requirements: PIP-03, PIP-10, PIP-13, PIP-25.

Covers the card's main example and failure example, and these checks:
- an original with `light` damage takes the local chain (F-56's adapters stubbed), and a passing
  copy becomes `enhanced.png` and its matte `mask.png` in the original's frame, recorded with the
  route, the models, the alignment and drift scores, the seconds and "used";
- a local-chain copy failing the drift check isn't used: the descreened original is used alone,
  its matte is the mask, and the record says why;
- `heavy` damage, a remake, a `try_again` note and a local matte failing PIP-19 each go to the
  edit fallback; the note is added to the prompt and recorded; the seed changes with the attempt;
- on a remake with no fresh copy possible, the outcome says so, and no further call is made for
  that attempt (and, on attempt 0, the local chain's result stands);
- every edited copy is aligned and drift-checked by F-30's code before use, and a copy that moves
  features is refused, naming the drift;
- a second try on the same original and attempt makes no new call (the step cache), and a remake
  makes exactly one new edit call;
- every step's seconds go into the time ledger (F-17's `record_time`).
The edit fallback's own exchange with ComfyUI is in `test_f19_edit_fallback.py`, the cloud route in
`test_f19_cloud.py`, what the edit routes are sent (PIP-22) in `test_f19_edit_fallback.py`.

Shapes fixed here (the card names the functions; where it's silent, the plainest form):

`src/portraits/restore/route.py`
- `CopyOptions` (a dataclass, built with keywords, every field optional): `attempt: int = 0`
  (0 is the first draft; 1 or more is a remake, PIP-10), `note: str | None = None` (a library
  `try_again` note), `damage: str = "none"` (the pre-check's rating: `"none"`, `"light"` or
  `"heavy"`, compared with `restore.edit_fallback.damage_threshold` as none 0, light 1, heavy 2),
  `force_route: str | None = None` (for the trial: `"local_chain"`, `"edit_fallback"` or
  `"cloud_edit"`).
- `make_copy(ctx, original, opts, *, upscaler=None, matter=None) -> CopyOutcome`
  - `ctx`: F-04's `Ctx` (`make_test_ctx`): `ctx.settings` (F-51), `ctx.db` (the step cache and
    the time ledger), `ctx.clock` (every step's seconds are differences of `ctx.clock.now()`, and
    `ctx.clock` is what F-56's `run_chain` is given as its `clock`), `ctx.models` (F-17's
    client or stub, for the cloud route only), `ctx.http` (F-06's one network client, through
    which the edit fallback reaches ComfyUI; the tests give it `make_http_client`'s client).
    `ctx.store` isn't used (the tests leave it refusing): make_copy writes no file to the
    archive; F-24 keeps the files.
  - `original`: read by attribute only: `rgb` (H x W x 3 uint8, as F-39's `decode_image`
    gives), `face` (F-12's `FaceResult` attributes, in the original's pixels), `sha256` (the
    original file's SHA-256, the step cache's key), `teacher_id`, `run_id` (both go into the
    time ledger). The tests pass a `types.SimpleNamespace`.
  - `upscaler`, `matter`: F-56's adapters, used only through `upscale(rgb)` and `matte(rgb)`
    (duck-typed; the tests pass F-56's `StubUpscaler`/`StubMatter`, or spies around them). When
    None, they're F-56's `Upscaler`/`Matter` built from settings. Every cut-out, on every route,
    is `matter.matte(...)` of the copy in use (or of the descreened original): never a
    generative call (PIP-03).
  - the route, as the card's three steps say: attempt 0, no note, damage under the threshold:
    the local chain (F-56's `run_chain`); heavy damage, a remake, a note, a local matte failing
    PIP-19, or `force_route="edit_fallback"`: the edit fallback (`edit_locally`, seeded by the
    attempt); the edit fallback unavailable (`EditFallbackUnavailable`, or
    `restore.edit_fallback.enabled` off) or its copy refused (alignment, drift or PIP-19): the
    cloud edit, only with `models.cloud.enabled` on and the caps allowing; otherwise, on attempt
    0, the local chain's result stands (the chain is run then if it hasn't been), and on a remake
    the outcome is "no fresh copy". A remake never runs the local chain.
- `CopyOutcome` (read by attribute):
  - `route`: `"local_chain"`, `"edit_fallback"`, `"cloud_edit"` or `"none"` (the package
    contract's `made_with.enhance_route`); `"none"` when no copy could be made;
  - `enhanced`: the copy to blend, an F-30 `EnhancedCopy` (its `.rgb` and `.alignment`, as
    F-41's `render_portrait` takes it) when `used`, otherwise None (so a refused copy can never
    be blended);
  - `enhanced_png`: the bytes of `enhanced.png`: the copy as its route returned it, kept even
    when not used (PIP-13); None only when no copy was made;
  - `mask`: H x W float32 0..1 in the original's own frame (`> 0.5` the figure); `mask_png`: the
    bytes of `mask.png`, an 8-bit grey PNG of the same size, white the person;
  - `limits`: F-15's `LimitResult` for that mask (`ok`, `failed`);
  - `used`: bool; `reason`: None when used, else a str (a drift refusal names "drift"; a remake
    with no copy says "no fresh copy");
  - `alignment`: the copy's alignment correlation (float) or None; `drift`: its drift in dot
    cells (float) or None. A copy refused for drift keeps its drift score;
  - `models`: dict, the model per role: `"upscale"` and `"cutout"` for the local chain (from
    `restore.upscaler.file` and `restore.matte.file`, the file's name in the value), `"edit"` and
    `"cutout"` for an edit route (`restore.edit_fallback.model`, or `models.cloud.image_model`);
  - `image_family`: the family (`models.families`) of the generative model that made the copy,
    or None for the local chain; F-21 sends a draft whose family matches the check model's to
    the alternate checker (PIP-09);
  - `prompt_version`: `"v2"` (enhance.md's version, ruling 2026-12-10) for an edit route, else
    None;
  - `note`: the `try_again` note used, or None; `seed`: the edit fallback's seed (int), else None;
  - `attempt`: the attempt it was made for;
  - `seconds`: float, every step make_copy ran for this outcome; `cost_usd`: float, the cloud's
    cost (0 on the local routes).
- The step cache (F-04's `step_cache`, through `ctx.db`): a second `make_copy` of the same
  original (same `sha256`), attempt and note runs no step again and gives the same outcome.
- The time ledger: each step's seconds are written with F-17's `record_time`, with the
  original's `run_id` and `teacher_id`; for one make_copy, the rows it adds sum to
  `outcome.seconds`, and each timed step is its own row. (The cloud call's seconds are booked by
  F-17's client itself.)

`EditFallbackUnavailable` is in `src/portraits/restore/edit_fallback.py` (see
`test_f19_edit_fallback.py`). ComfyUI's address is `models.comfyui.endpoint`; the tests point it
at a fake ComfyUI on loopback that answers with F-30's synthetic copies (read-only from
`tests/fixtures/f30/`).
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import numpy as np
import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "f19" / "f19_helpers.py"


def load_helpers():
    name = "f19_helpers"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, _HELPERS)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


H = load_helpers()
pytestmark = pytest.mark.loopback


def _route():
    from portraits.restore import route

    return route


def _opts(**kw):
    return _route().CopyOptions(**kw)


def _setup(tmp_path, monkeypatch, comfy=None, overrides=None, *, cloud=False, models=None):
    ov = dict(overrides or {})
    if comfy is not None:
        ov["models.comfyui.endpoint"] = comfy.endpoint
    settings, env = H.settings_and_env(tmp_path, monkeypatch, ov, cloud=cloud)
    clock = H.fake_clock()
    http = H.ClientSpy(H.http_client(settings, env, clock, tmp_path))
    ctx = H.make_ctx(settings, env, clock=clock, models=models, http=http)
    return settings, ctx, clock


def _edit_answers(settings, *, moved=False):
    """The example's original, cut-out and face, F-30's synthetic copy as the edit model's PNG,
    and a matter that gives the copy's true figure for that copy's size."""
    rgb, cut, face = H.example()
    ex = H.edit_copies(H.EXAMPLE, settings)
    copy = ex["moved"] if moved else ex["keyed"]
    matter = H.SizeMatter(cut, {ex["figure"].shape[:2]: ex["figure"]})
    return rgb, cut, face, H.to_png(copy), matter


# --- main example: light damage takes the local chain, and its copy is used ---------------------


def test_f19_light_damage_takes_the_local_chain_and_a_passing_copy_becomes_enhanced_and_mask_png(
    tmp_path, monkeypatch
):
    rgb, cut, face = H.example()
    before = rgb.copy()
    with H.FakeComfyUI(H.to_png(np.zeros((8, 8, 3)))) as comfy:
        settings, ctx, _ = _setup(tmp_path, monkeypatch, comfy)
        up = H.SpyUpscaler(H.stub_upscaler())
        matter = H.SpyMatter(H.stub_matter(cut))

        out = _route().make_copy(
            ctx, H.original(rgb, face), _opts(damage="light"), upscaler=up, matter=matter
        )

        assert comfy.calls() == 0  # no edit call on this route
    np.testing.assert_array_equal(rgb, before)
    h, w = rgb.shape[:2]

    assert out.route == "local_chain"
    assert out.used is True, out.reason
    assert out.reason is None
    assert len(up.inputs) == 1
    # the copy: enhanced.png is the chain's copy at the upscaler's size (4 for the stand-in)
    assert out.enhanced is not None
    info = H.png_info(out.enhanced_png)
    assert info["format"] == "PNG"
    assert (info["height"], info["width"]) == (4 * h, 4 * w)
    # the mask: in the original's frame, as an 8-bit grey PNG, white the person
    mask = np.asarray(out.mask, np.float32)
    assert mask.shape == (h, w)
    assert H.iou(mask, cut) >= 0.97
    minfo = H.png_info(out.mask_png)
    assert minfo["format"] == "PNG" and minfo["mode"] == "L"
    assert (minfo["height"], minfo["width"]) == (h, w)
    assert H.iou(H.decode(out.mask_png), cut) >= 0.97
    assert out.limits.ok is True, out.limits.failed
    # the record
    assert float(out.alignment) >= 0.99
    assert out.drift is not None
    assert 0 <= float(out.drift) <= settings.recipe["enhance_max_drift_cells"]
    up_name = Path(settings.value("restore.upscaler.file")).stem
    matte_name = Path(settings.value("restore.matte.file")).stem
    assert up_name in out.models["upscale"]
    assert matte_name in out.models["cutout"]
    assert "edit" not in out.models
    assert out.image_family is None
    assert out.prompt_version is None
    assert out.seed is None
    assert out.note is None
    assert out.attempt == 0
    assert float(out.seconds) >= 0
    assert float(out.cost_usd) == 0.0


# --- a chain copy failing the drift check isn't used ---------------------------------------------


def test_f19_a_chain_copy_failing_the_drift_check_is_not_used_and_the_descreened_original_is_matted(
    tmp_path, monkeypatch
):
    rgb, cut, face = H.example()
    h, w = rgb.shape[:2]
    with H.FakeComfyUI(H.to_png(np.zeros((8, 8, 3)))) as comfy:
        settings, ctx, _ = _setup(tmp_path, monkeypatch, comfy)
        cell = H.cell_px(face, settings)
        kps_copy = np.asarray(face.landmarks) * 4 + 1.5  # the 4x stand-in copy's pixels

        def move(enlarged):
            pts = kps_copy[[0, 1, 3, 4]]
            moved = H.f30().move_features(np.asarray(enlarged, np.float32), pts, 4 * cell, 1.2)
            return np.clip(moved, 0, 1).astype(np.float32)

        matter = H.SpyMatter(H.stub_matter(cut))
        out = _route().make_copy(
            ctx,
            H.original(rgb, face),
            _opts(damage="none"),
            upscaler=H.stub_upscaler(distortion=move),
            matter=matter,
        )

        assert comfy.calls() == 0  # a drift refusal on attempt 0 isn't a reason to edit
    assert out.route == "local_chain"
    assert out.used is False
    assert out.enhanced is None  # nothing to blend
    assert isinstance(out.reason, str) and "drift" in out.reason.lower(), out.reason
    assert out.drift is not None
    assert float(out.drift) > settings.recipe["enhance_max_drift_cells"]
    # the copy is still kept (PIP-13)
    assert out.enhanced_png is not None
    # the mask is the matte of the descreened original, in its frame
    assert matter.inputs, "the matter was never called"
    last = np.asarray(matter.inputs[-1])
    assert last.shape == (h, w, 3), last.shape
    expected = H.descreened(rgb, face, settings)
    assert float(np.abs(H.grey_of(last) - expected).mean()) <= 0.02
    mask = np.asarray(out.mask, np.float32)
    assert mask.shape == (h, w)
    assert H.iou(mask, cut) >= 0.97


# --- what goes to the edit fallback --------------------------------------------------------------

_TO_EDIT = {
    "heavy damage": {"damage": "heavy"},
    "a remake": {"attempt": 1},
    "a try_again note": {"note": "the eyes look smudged; restore them gently"},
    "a local matte failing PIP-19": {},
    "a forced route": {"force_route": "edit_fallback"},
}


@pytest.mark.parametrize("case", list(_TO_EDIT))
def test_f19_heavy_damage_a_remake_a_note_and_a_local_matte_failing_pip19_go_to_the_edit_fallback(
    case, tmp_path, monkeypatch
):
    settings0, _ = H.settings_and_env(tmp_path, monkeypatch)
    rgb, cut, face, copy_png, matter = _edit_answers(settings0)
    h, w = rgb.shape[:2]
    if case == "a local matte failing PIP-19":
        # the chain's 4x copy is matted as the full square: PIP-19 refuses it (fills > 80%)
        matter.by_size[(4 * h, 4 * w)] = np.ones((4 * h, 4 * w), np.float32)
    with H.FakeComfyUI(copy_png) as comfy:
        settings, ctx, _ = _setup(tmp_path, monkeypatch, comfy)
        up = H.SpyUpscaler(H.stub_upscaler())
        kw = {"damage": "light", **_TO_EDIT[case]}

        orig = H.original(rgb, face)
        out = _route().make_copy(ctx, orig, _opts(**kw), upscaler=up, matter=matter)

        assert len(comfy.prompts) == 1, comfy.log
        sent = comfy.prompts[0]["prompt"]
    if case == "a local matte failing PIP-19":
        assert len(up.inputs) == 1  # the chain ran first, and its matte failed
    else:
        assert up.inputs == []  # the chain isn't run when the edit fallback comes first
    assert out.route == "edit_fallback"
    assert out.used is True, out.reason
    assert out.enhanced is not None
    assert out.limits.ok is True, out.limits.failed
    assert H.iou(np.asarray(out.mask), cut) >= 0.9
    edit_model = settings.value("restore.edit_fallback.model")
    assert out.models["edit"] == edit_model
    assert "cutout" in out.models
    assert out.image_family == settings.value("models.families")[edit_model]
    assert out.prompt_version == H.PROMPT_VERSION
    assert isinstance(out.seed, int)
    assert out.seed in H.seeds_in(sent)
    texts = [s for s in H.strings_in(sent) if H.RESTORATION_LINE in s]
    assert texts, "the prompt (enhance.md) isn't in the queued workflow"
    if case == "a try_again note":
        note = _TO_EDIT[case]["note"]
        assert any(note in s for s in texts), "the note isn't added to the prompt"
        assert out.note == note
    else:
        assert out.note is None
    assert float(out.cost_usd) == 0.0


def test_f19_the_damage_threshold_comes_from_settings(tmp_path, monkeypatch):
    settings0, _ = H.settings_and_env(tmp_path, monkeypatch)
    rgb, _cut, face, copy_png, matter = _edit_answers(settings0)
    with H.FakeComfyUI(copy_png) as comfy:
        _, ctx, _ = _setup(
            tmp_path, monkeypatch, comfy, {"restore.edit_fallback.damage_threshold": 1}
        )
        up = H.SpyUpscaler(H.stub_upscaler())
        out = _route().make_copy(
            ctx, H.original(rgb, face), _opts(damage="light"), upscaler=up, matter=matter
        )
        assert len(comfy.prompts) == 1
    assert up.inputs == []
    assert out.route == "edit_fallback"


def test_f19_the_seed_changes_with_the_attempt(tmp_path, monkeypatch):
    settings0, _ = H.settings_and_env(tmp_path, monkeypatch)
    rgb, _cut, face, copy_png, matter = _edit_answers(settings0)
    with H.FakeComfyUI(copy_png) as comfy:
        _, ctx, _ = _setup(tmp_path, monkeypatch, comfy)
        orig = H.original(rgb, face)
        first = _route().make_copy(
            ctx, orig, _opts(attempt=1), upscaler=H.stub_upscaler(), matter=matter
        )
        second = _route().make_copy(
            ctx, orig, _opts(attempt=2), upscaler=H.stub_upscaler(), matter=matter
        )
        assert len(comfy.prompts) == 2
        seeds = [H.seeds_in(p["prompt"]) for p in comfy.prompts]
    assert first.seed != second.seed
    assert first.seed in seeds[0] and second.seed in seeds[1]
    assert set(seeds[0]) != set(seeds[1])


# --- failure example: a remake with no fresh copy possible ---------------------------------------


def test_f19_on_a_remake_with_no_fresh_copy_possible_the_outcome_says_so_and_no_further_call(
    tmp_path, monkeypatch
):
    from portraits.models.stub import stub_model_client

    rgb, cut, face = H.example()
    stub = stub_model_client({"enhance": [H.to_png(np.zeros((8, 8, 3)))]})
    with H.FakeComfyUI(None, mode="prompt_error") as comfy:
        _, ctx, _ = _setup(tmp_path, monkeypatch, comfy, models=stub)
        up = H.SpyUpscaler(H.stub_upscaler())
        matter = H.SpyMatter(H.stub_matter(cut))

        out = H.run_with_limit(
            lambda: _route().make_copy(
                ctx, H.original(rgb, face), _opts(attempt=1), upscaler=up, matter=matter
            )
        )

        assert len(comfy.prompts) == 1  # the edit fallback was asked once, and failed
    assert out.route == "none"
    assert out.used is False
    assert out.enhanced is None
    assert out.enhanced_png is None
    assert isinstance(out.reason, str) and "no fresh copy" in out.reason.lower(), out.reason
    # no other call for that attempt: no cloud request (it's off), and the chain isn't rerun
    assert stub.requests == []
    assert up.inputs == []
    assert matter.inputs == []
    assert float(out.cost_usd) == 0.0


def test_f19_on_attempt_0_with_no_edit_fallback_and_the_cloud_off_the_local_chain_stands(
    tmp_path, monkeypatch
):
    rgb, cut, face = H.example()
    with H.FakeComfyUI(None, mode="prompt_error") as comfy:
        _, ctx, _ = _setup(tmp_path, monkeypatch, comfy)
        up = H.SpyUpscaler(H.stub_upscaler())
        out = H.run_with_limit(
            lambda: _route().make_copy(
                ctx,
                H.original(rgb, face),
                _opts(damage="heavy"),
                upscaler=up,
                matter=H.stub_matter(cut),
            )
        )
        assert len(comfy.prompts) == 1
    assert out.route == "local_chain"
    assert out.used is True, out.reason
    assert len(up.inputs) == 1
    assert out.limits.ok is True


# --- an edited copy that moves features is refused -----------------------------------------------


def test_f19_every_edited_copy_is_drift_checked_and_one_that_moves_features_is_refused_for_drift(
    tmp_path, monkeypatch
):
    settings0, _ = H.settings_and_env(tmp_path, monkeypatch)
    rgb, _cut, face, moved_png, matter = _edit_answers(settings0, moved=True)
    with H.FakeComfyUI(moved_png) as comfy:
        settings, ctx, _ = _setup(tmp_path, monkeypatch, comfy)
        up = H.SpyUpscaler(H.stub_upscaler())
        out = _route().make_copy(
            ctx, H.original(rgb, face), _opts(attempt=1), upscaler=up, matter=matter
        )
        assert len(comfy.prompts) == 1
    assert out.used is False
    assert out.enhanced is None
    assert isinstance(out.reason, str) and "drift" in out.reason.lower(), out.reason
    assert out.drift is not None
    assert float(out.drift) > settings.recipe["enhance_max_drift_cells"]
    assert up.inputs == []  # a remake never reruns the chain


# --- the step cache ------------------------------------------------------------------------------


def test_f19_a_second_try_makes_no_new_call_and_a_remake_makes_exactly_one_edit_call(
    tmp_path, monkeypatch
):
    settings0, _ = H.settings_and_env(tmp_path, monkeypatch)
    rgb, cut, face, copy_png, edit_matter = _edit_answers(settings0)
    with H.FakeComfyUI(copy_png) as comfy:
        _, ctx, _ = _setup(tmp_path, monkeypatch, comfy)
        orig = H.original(rgb, face)
        up = H.SpyUpscaler(H.stub_upscaler())
        matter = H.SpyMatter(edit_matter)

        def run(**kw):
            return _route().make_copy(ctx, orig, _opts(**kw), upscaler=up, matter=matter)

        first = run(attempt=0)
        calls = (len(up.inputs), len(matter.inputs))
        again = run(attempt=0)
        assert (len(up.inputs), len(matter.inputs)) == calls  # no step ran again
        assert comfy.prompts == []
        assert again.route == first.route == "local_chain"
        assert again.used == first.used
        assert again.enhanced_png == first.enhanced_png
        assert again.mask_png == first.mask_png

        remake = run(attempt=1)
        assert len(comfy.prompts) == 1  # exactly one new edit call
        assert len(up.inputs) == calls[0]  # and the chain isn't rerun
        remake_again = run(attempt=1)
        assert len(comfy.prompts) == 1
        assert len(comfy.uploads) == 1
    assert remake.route == remake_again.route == "edit_fallback"
    assert remake_again.enhanced_png == remake.enhanced_png
    assert remake_again.seed == remake.seed


# --- the time ledger -----------------------------------------------------------------------------


def _ledger(ctx):
    return H.rows(
        ctx.db,
        "SELECT run_id, teacher_id, step, backend, model, seconds FROM worker_time"
        " WHERE run_id = ?",
        (H.RUN_ID,),
    )


def test_f19_every_local_chain_steps_seconds_go_into_the_time_ledger(tmp_path, monkeypatch):
    rgb, cut, face = H.example()
    with H.FakeComfyUI(H.to_png(np.zeros((8, 8, 3)))) as comfy:
        _, ctx, clock = _setup(tmp_path, monkeypatch, comfy)
        up = H.SpyUpscaler(H.stub_upscaler(), clock=clock, seconds=7.0)
        matter = H.SpyMatter(H.stub_matter(cut), clock=clock, seconds=3.0)

        out = _route().make_copy(ctx, H.original(rgb, face), _opts(), upscaler=up, matter=matter)

    assert out.route == "local_chain" and out.used is True, out.reason
    assert len(up.inputs) == 1 and len(matter.inputs) == 1
    assert float(out.seconds) == pytest.approx(10.0)
    rows = _ledger(ctx)
    assert rows, "no row in worker_time"
    assert all(r["teacher_id"] == H.TEACHER for r in rows)
    assert sum(float(r["seconds"]) for r in rows) == pytest.approx(10.0)
    secs = [float(r["seconds"]) for r in rows]
    assert any(s == pytest.approx(7.0) for s in secs), secs  # the upscale, its own row
    assert any(s == pytest.approx(3.0) for s in secs), secs  # the matte, its own row


def test_f19_the_edit_fallbacks_seconds_go_into_the_time_ledger(tmp_path, monkeypatch):
    settings0, _ = H.settings_and_env(tmp_path, monkeypatch)
    rgb, _cut, face, copy_png, matter = _edit_answers(settings0)
    with H.FakeComfyUI(copy_png, pending_polls=2) as comfy:
        _, ctx, clock = _setup(tmp_path, monkeypatch, comfy)
        start = clock.now()
        out = H.run_with_limit(
            lambda: _route().make_copy(
                ctx,
                H.original(rgb, face),
                _opts(attempt=1),
                upscaler=H.stub_upscaler(),
                matter=matter,
            )
        )
        assert comfy.polls() >= 3
    assert out.route == "edit_fallback" and out.used is True, out.reason
    waited = (clock.now() - start).total_seconds()
    assert waited > 0  # the polls waited on ctx.clock
    assert float(out.seconds) > 0
    rows = _ledger(ctx)
    assert rows, "no row in worker_time"
    assert all(r["teacher_id"] == H.TEACHER for r in rows)
    assert sum(float(r["seconds"]) for r in rows) == pytest.approx(float(out.seconds))
    assert float(out.seconds) <= waited + 1e-6
