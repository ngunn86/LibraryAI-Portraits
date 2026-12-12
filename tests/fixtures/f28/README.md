# F-28 fixtures

**Hand-made, nothing recorded.** The sources' hosts are blocked from the cloud workspace, and the
trial and the side-by-side sit above the sources, so nothing here is a recording.

- `survey_report.json`: a hand-made report in F-38's shape (`dataclasses.asdict(SurveyReport)`,
  as its `runs` row keeps it) for sixteen made-up teachers, with made-up source ids, plus the
  trial set's `curation` (TRI-02: each curated item's case and expected outcome, and two
  same-photograph pairs). Written once by a throwaway script; edit it by hand if needed. The
  real curated report is made from the workstation's survey in F-52.
- `f28_helpers.py`: test helpers, not product code. It loads F-23's stub world
  (`tests/fixtures/f23/world.py`) read-only, gives the product F-17's real model client, and
  answers the local model server and OpenRouter over a stand-in HTTP port (see its docstring
  for why: the side-by-side compares the two backends, and the sub-budgets and the cache are
  F-17's client's). The owner's examples are read in place from `design/portraits/`, with the
  prototype's face boxes and cut-outs from `prototype/fixtures/` (never copied or changed).
