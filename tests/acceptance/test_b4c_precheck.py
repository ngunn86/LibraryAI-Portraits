"""Batch B4c regression tests: the pre-check's face box and caption names (Neon 4.7, parts 1
and 2; PIP-02).

Shapes these tests fix (beyond F-18's locked tests, which still hold):
- **The face box (Neon 4.7.1):** code requires `x1 > x0` and `y1 > y0` of the model's
  `face_box` (`[x0, y0, x1, y1]`), whether or not the source gave the original's size. A box
  that is inverted or has no area fails the pre-check, with a reason holding the words
  "face box" (any case), even when the model said pass.
- **Caption names (Neon 4.7.2):**
  - a `caption_names` that is empty or only whitespace counts as no name (as null): it fails
    nothing;
  - before comparing with the teacher's `name` and `aliases`, both sides are normalised: accents
    stripped (NFKD, combining marks dropped), case and punctuation ignored as before, the
    honorific prefixes `rev`, `dr`, `mr`, `mrs`, `ms`, `prof`, `brother` and `sister` removed
    from the front, and trailing years (four-digit numbers, a range too) removed from the end.
  - Another person's name still fails, titled or dated or not.

Fixtures: F-18's helpers (read-only) through `tests/fixtures/b4c/b4c_helpers.py`, which adds two
teachers to the test's database: `emile-coue` ("\u00c9mile Cou\u00e9") and `emmet-fox` ("Emmet
Fox"). No model is called.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _helpers():
    name = "b4c_helpers"
    if name in sys.modules:
        return sys.modules[name]
    path = ROOT / "tests" / "fixtures" / "b4c" / "b4c_helpers.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


B = _helpers()
H18 = B.f18()


def _ctx(answer):
    ctx, stub = H18.stub_ctx([answer])
    B.add_teachers(ctx.db)
    return ctx, stub


def _box_reason(reasons) -> bool:
    return any("face box" in str(r).lower() for r in reasons)


# --- Neon 4.7.1: the face box's geometry --------------------------------------------------------


@pytest.mark.parametrize(
    ("box", "width", "height"),
    [
        ([0.5, 0.5, 0.2, 0.5], None, None),  # inverted, no size from the source
        ([0.3, 0.2, 0.3, 0.6], None, None),  # no width, no size from the source
        ([0.3, 0.6, 0.7, 0.2], None, None),  # inverted height, no size from the source
        ([0.2, 0.6, 0.8, 0.4], 1000, 1400),  # wide enough, but upside down
        ([0.2, 0.5, 0.8, 0.5], 1000, 1400),  # wide enough, but no height
    ],
)
def test_b4c_an_inverted_or_empty_face_box_fails_the_precheck(box, width, height):
    """Neon 4.7.1: a face box whose corners are inverted, or which has no area, fails, with a
    reason naming the face box, though the model said pass."""
    from portraits.models.precheck import precheck

    ctx, stub = _ctx(H18.canned("pass", face_box=box, caption_names=None))
    v = precheck(ctx, H18.candidate(H18.clean_preview(), width=width, height=height))

    assert len(stub.requests) == 1
    assert v.verdict == "fail", v.reasons
    assert v.passed is False
    assert _box_reason(v.reasons), v.reasons


def test_b4c_a_sound_face_box_still_passes_with_or_without_the_sources_size():
    """Neon 4.7.1 (guard): the new check refuses nothing sound."""
    from portraits.models.precheck import precheck

    for width, height in ((1000, 1400), (None, None)):
        ctx, _ = _ctx(H18.canned("pass", face_box=[0.3, 0.16, 0.62, 0.52], caption_names=None))
        v = precheck(ctx, H18.candidate(H18.clean_preview(), width=width, height=height))
        assert v.verdict == "pass", v.reasons


# --- Neon 4.7.2: caption names ------------------------------------------------------------------


@pytest.mark.parametrize("names", ["", "   ", "\t\n "])
def test_b4c_an_empty_or_whitespace_caption_name_counts_as_none(names):
    """Neon 4.7.2: `caption_names` of "" or whitespace is no name, not someone else's."""
    from portraits.models.precheck import precheck

    ctx, _ = _ctx(H18.canned("pass", caption_text=None, caption_names=names))
    v = precheck(ctx, H18.candidate(H18.clean_preview(), teacher_id="charles-fillmore"))
    assert v.verdict == "pass", v.reasons
    assert not any("caption" in str(r) for r in v.reasons)


@pytest.mark.parametrize(
    ("teacher_id", "names"),
    [
        ("charles-fillmore", "Rev. Charles Fillmore"),
        ("charles-fillmore", "Dr Charles Fillmore"),
        ("charles-fillmore", "Brother Charles Fillmore"),
        ("charles-fillmore", "Mr. Charles Sherlock Fillmore"),  # an alias, titled
        ("charles-fillmore", "Charles Fillmore, 1920"),
        ("charles-fillmore", "Charles Fillmore (1854-1948)"),
        ("charles-fillmore", "REV. CHARLES FILLMORE, 1920."),
        ("emilie-cady", "Sister H. Emilie Cady"),
        ("emilie-cady", "Mrs. Harriet Emilie Cady"),
        ("emilie-cady", "Ms. H. \u00c9milie Cady"),  # an accent the teacher's name hasn't
        ("emile-coue", "Emile Coue"),  # no accents; the teacher's name has them
        ("emile-coue", "\u00c9mile Cou\u00e9"),
        ("emile-coue", "E\u0301mile Coue\u0301"),  # decomposed accents
        ("emile-coue", "Prof. Emile Coue, 1922"),
        ("emmet-fox", "Dr. Emmet Fox"),
        ("emmet-fox", "Emmet Fox 1886"),
    ],
)
def test_b4c_a_caption_naming_the_teacher_with_a_title_a_year_or_other_accents_passes(
    teacher_id, names
):
    """Neon 4.7.2: titles, trailing years and accents don't make the teacher someone else."""
    from portraits.models.precheck import precheck

    ctx, _ = _ctx(H18.canned("pass", caption_text=names, caption_names=names))
    v = precheck(ctx, H18.candidate(H18.clean_preview(), teacher_id=teacher_id))
    assert v.verdict == "pass", (names, v.reasons)


@pytest.mark.parametrize(
    ("teacher_id", "names"),
    [
        ("charles-fillmore", "Rev. Myrtle Fillmore"),
        ("charles-fillmore", "Sister Myrtle Fillmore, 1920"),
        ("charles-fillmore", "Dr. Emmet Fox"),
        ("emmet-fox", "Dr. Emmet Foxworth"),
        ("emile-coue", "Prof. \u00c9mile Zola, 1902"),
    ],
)
def test_b4c_another_persons_name_still_fails_with_a_title_or_a_year(teacher_id, names):
    """Neon 4.7.2 (guard): the normalising never turns another person into the teacher."""
    from portraits.models.precheck import precheck

    ctx, _ = _ctx(H18.canned("pass", caption_text=names, caption_names=names))
    v = precheck(ctx, H18.candidate(H18.clean_preview(), teacher_id=teacher_id))
    assert v.verdict == "fail", names
    assert any(names in str(r) for r in v.reasons), v.reasons
