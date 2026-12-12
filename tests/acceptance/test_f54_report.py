"""F-54 (Phase 2 gate), check 3 (report): which sources are registered, and whether F-10 (the LoC)
or F-34 (Wellcome) was parked.

It prints one line, `F-54 registered sources: ...; parked: ...`, seen with `pytest -s` or in the
evidence file. It fails only when the registry itself is broken: it can't be loaded, Commons
(F-09, not parkable) is missing, or a source is named outside F-32's `SOURCES`, which the rights
log would refuse.
"""

from __future__ import annotations

PARKABLE = {"loc": "F-10", "wellcome": "F-34"}


def test_f54_report_which_sources_are_registered():
    from portraits.sources.registry import load_sources
    from portraits.sources.rights_log import SOURCES

    names = [s.name for s in load_sources()]
    parked = [f"{card} ({name})" for name, card in PARKABLE.items() if name not in names]
    print(f"\nF-54 registered sources: {', '.join(names)}; parked: {', '.join(parked) or 'none'}")

    assert "commons" in names
    assert set(names) <= set(SOURCES)
