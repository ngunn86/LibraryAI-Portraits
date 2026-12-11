# Review packet: phase 2, teachers and sources (2026-12-10)

For Gemini Neon. A review proposes; save your notes beside this file as `phase-2-gemini.md`.

## What to review

The branch `phase/2-teachers-sources`: compare https://github.com/ngunn86/LibraryAI-Portraits/compare/phase/1-foundations...phase/2-teachers-sources (Phase 1 isn't merged yet). It turns on reading the owner's authors list through GitHub, the outbound client with its allowlist, Wikidata, licences and credits, the rights log, the three picture sources (Commons, the Library of Congress, Wellcome), the coverage survey, and filling missing ids only when two authorities agree.

## The cards

See [phase-2-notes.md](phase-2-notes.md): F-02, F-06, F-08, F-07, F-32, F-09, F-31, F-10, F-34, F-38, F-35, the cleanup F-61 and the gate F-54.

## How it was built and checked

As in Phase 1 ([phase-1.md](phase-1.md)). **Every source response in the tests is hand-made** (the cloud workspace can't reach the sources); the real recordings come in Phase 6.

## Look hard at

1. **The allowlist** (`src/portraits/net/client.py`; SRC-01): can a request reach a host not on the list, through a redirect, an odd URL, a proxy, or http instead of https?
2. **Licences** (`src/portraits/sources/licences.py`; SRC-02, SRC-11, D-48): can an original that isn't public domain or openly licensed come out allowed? Are credits complete?
3. **Match rules** (`sources/commons.py`, `loc.py`, `wellcome.py`; SRC-03..SRC-05): can a picture of someone else, or a picture *by* the teacher, match?
4. **The owner's list** (`teachers/sync.py`, `teachers/enrich.py`; IN-12, IN-13, D-45, D-60): can the tool overwrite an id the owner gave, lose a teacher, or change a teacher's id?
5. **The rights log** (`sources/rights_log.py`; SRC-08, SRC-12): can an original lose its rights record, or a held one be treated as refused?
6. **The hand-made fixtures:** are any of the guesses about the real APIs likely wrong in a way that would make the code fail on real answers?
7. **Weight:** anything heavier than the owner asked for.

## Known and already queued

- Real recordings of every source (Phase 6, on the workstation).
- Enrichment runs only when F-25's nightly run passes `enrich=True`.
- Held nits are listed in the phase notes (for example a 404 on one Wellcome image record ending that teacher's search).
