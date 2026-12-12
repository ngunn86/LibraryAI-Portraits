"""F-55 (Phase 4 gate), check 4: with the local server down, the steps stop with
`ModelUnavailable` and nothing is set aside for it.

Requirements read: PIP-24 ("the step stops with 'model unavailable' after the settings'
retries: the teacher's job waits for the next run, nothing is set aside for it, and it never
switches to the cloud by itself"), RUN-04.

A stand-in llama-server on loopback (`StepServer(mode="drop")`, port 0) closes every connection
unanswered. The cloud is switched on, with its key, every step's route left `local`, to show the
client never turns to the cloud by itself. Each of the four checks is run on the owner's Fillmore
original through F-17's real client and F-06's real network client: the pre-check (F-18), the
draft check (F-21) on a draft made by the local chain (whose stubbed adapters need no server),
the tie-break (F-43's resolver inside F-42's grouping) and a note's kind (F-57).

"Nothing set aside" is checked on what Phase 4 could have written: no verdict comes back (each
step raises rather than giving a failed pre-check, a failed draft, "different" or a kind), the
step cache holds nothing a later run would reuse, no spend, no time booked, and the teacher's
`photographs` and `candidates` rows keep `set_aside_*`, `precheck` and `outcome` empty.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

_HELPERS = Path(__file__).resolve().parents[1] / "fixtures" / "f55" / "f55_helpers.py"


def _helpers():
    name = "f55_helpers"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, _HELPERS)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


H = _helpers()


def _add_photograph_and_candidate(db, preview: bytes) -> None:
    import hashlib

    db.execute(
        "INSERT INTO photographs (photograph_id, teacher_id, created) VALUES (?, ?, ?)",
        ("ph-f55", H.TEACHER, H.f17().T0.isoformat()),
    )
    db.execute(
        "INSERT INTO candidates (candidate_id, teacher_id, photograph_id, source, preview_sha256)"
        " VALUES (?, ?, ?, ?, ?)",
        ("cand-f55", H.TEACHER, "ph-f55", "commons", hashlib.sha256(preview).hexdigest()),
    )
    db.commit()


@pytest.mark.loopback
def test_f55_with_the_local_server_down_steps_stop_with_model_unavailable_and_nothing_set_aside(
    tmp_path, monkeypatch
):
    from portraits.imaging.recipe import PortraitInput, render_portrait
    from portraits.imaging.same_photo import group_by_photograph
    from portraits.models.client import ModelUnavailable
    from portraits.models.draft_check import DraftCheckOptions, draft_check
    from portraits.models.note_kind import classify_note
    from portraits.models.precheck import precheck
    from portraits.models.same_photo_check import unclear_resolver
    from portraits.restore.route import CopyOptions, make_copy

    h17, f19 = H.f17(), H.f19()
    rgb, cut, face = f19.example()
    preview = H.to_png(rgb)
    with H.StepServer(mode="drop") as server:
        ctx, http = H.real_client_ctx(
            tmp_path,
            monkeypatch,
            cloud=True,
            overrides={"models.local.endpoint": server.endpoint, "models.retries": 1},
        )
        run_id = H.started_run(ctx.db)
        _add_photograph_and_candidate(ctx.db, preview)
        cand = H.f18().candidate(preview, teacher_id=H.TEACHER, run_id=run_id)

        # the copy needs no model server: made first, so the draft check has a real draft
        outcome = make_copy(
            ctx,
            f19.original(rgb, face, teacher_id=H.TEACHER, run_id=run_id),
            CopyOptions(damage="light"),
            upscaler=f19.stub_upscaler(),
            matter=f19.stub_matter(cut),
        )
        draft = render_portrait(
            PortraitInput(original=rgb, face=face, mask=outcome.mask, enhanced=outcome.enhanced),
            ctx.settings,
        ).images["white-1000"]
        cache_before = h17.count(ctx.db, "step_cache")
        time_before = h17.count(ctx.db, "worker_time")
        resolver = unclear_resolver(ctx)

        steps = {
            "precheck": lambda: precheck(ctx, cand),
            "draft_check": lambda: draft_check(
                ctx, draft, preview, DraftCheckOptions(teacher_id=H.TEACHER, run_id=run_id)
            ),
            "same_photo": lambda: group_by_photograph(
                H.same_photo_items(rgb), resolver, H.always_unclear()
            ),
            "note_kind": lambda: classify_note(ctx, H.NOTE),
        }
        for name, step in steps.items():
            with pytest.raises(ModelUnavailable):
                h17.run_with_limit(step, 60)
                pytest.fail(f"{name} gave an answer with the server down")
        seen = server.seen

    # each step tried the local server, with the settings' retry (2 tries each), and stopped
    assert [H.step_of(s["body"]) for s in seen] == [s for s in H.STEPS for _ in range(2)]
    # never the cloud by itself, though it is on and the key is set
    assert http.calls and all(url.startswith(server.endpoint) for _, url in http.calls)
    assert not any("openrouter" in url for _, url in http.calls)
    assert h17.count(ctx.db, "spend") == 0
    # nothing a later run would reuse, and no time booked for answers that never came
    assert h17.count(ctx.db, "step_cache") == cache_before
    assert h17.count(ctx.db, "worker_time") == time_before
    assert resolver.verdicts == []  # no pair was judged
    # nothing set aside
    photo = H.rows(ctx.db, "SELECT * FROM photographs")
    assert len(photo) == 1
    assert photo[0]["set_aside_reason"] is None
    assert photo[0]["set_aside_at"] is None
    assert photo[0]["set_aside_run_id"] is None
    cands = H.rows(ctx.db, "SELECT * FROM candidates")
    assert len(cands) == 1
    assert cands[0]["precheck"] is None
    assert cands[0]["outcome"] is None
    assert cands[0]["outcome_reason"] is None
