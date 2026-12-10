# Reviews

Other AI tools review the work here, so their feedback is kept apart from the spec and every point can be traced back. A review proposes; nothing changes until Claude brings its points to the owner (only those that are the owner's to decide) and the decisions are written into the notes.

Two kinds of review land here:
- **milestone audits** during the build: one per phase, by Gemini Neon (D-74, as in Library-AI Rev1);
- **plan reviews** before or between phases, like the Argon round of 2026-10-20.

## Milestone audits (from Phase 1)

At each phase's close the conductor follows [How a phase is built](../reference/build-process.md), "The phase's close". The files, for phase N:

| File | Written by | What it holds |
| --- | --- | --- |
| `phase-N.md` | Claude | **The review packet**: what to review, the cards, how they were built and checked, what to look hard at, what's known and queued |
| `phase-N-gemini.md` | the owner saves Neon's reply | Neon's findings, numbered, each with a severity: must-fix, should-fix or nit |
| `phase-N-gemini-triage.md` | Claude | **The triage**: each finding, whether it's accepted, its batch and its fix, then "How it went" once the fixes merge |
| `phase-N-gemini-2.md`, `-2-triage.md` | as above | A second round, when the first asked for fixes |
| `phase-N-notes.md` | Claude | **The phase's notes**: how it went, the rulings, what the reviews caught, the red runs that weren't a card's code |

### The review packet (`phase-N.md`)

1. **Header:** "Review packet: phase N, <name> (date)". For Gemini Neon; a review proposes; save your notes beside this file as `phase-N-gemini.md`.
2. **What to review:** the branch `phase/<n>-<name>` on GitHub (`https://github.com/ngunn86/libraryai-portraits`), and the compare that shows only this phase (`phase/<n-1>-<name>...phase/<n>-<name>` while the earlier phase isn't merged; otherwise `main...phase/<n>-<name>`); what the phase turns on, in two or three sentences.
3. **The cards:** a table of each card and what it built.
4. **How it was built and checked:** tests first by a separate session and locked; built by a second; the tests run in a clean venv on each card's final commit; a fresh review, with a second look at fix commits; the gate's tests by a verifier.
5. **Look hard at:** numbered areas, each naming the files and the requirement IDs, and the question to ask (for example: can a request leave the allowlist? can a key reach a log, a package or a `--json` answer? can a decision from the library be applied twice? can a package change after its manifest is written? can a portrait go out without its rights record?), plus weight: anything heavier than the owner asked for.
6. **Known and already queued:** what Claude already knows and has put off, with where.

### The triage (`phase-N-gemini-triage.md`)

- One opening paragraph: how many findings of each severity, how many accepted, which need the owner, and the batches (a batch is built like a card on `review/phase-N-gemini`: failing regression tests first, locked, then the fix, the test run and a fresh review).
- A table: `#`, severity, finding (with the IDs it touches), batch, the fix (Claude's choices marked).
- **How it went** (date), filled in after the merge: the merge commits, what the fresh reviews added beyond Neon's findings, the choices kept, and the lessons written into the playbook, the briefs and [gotchas](../gotchas/).

### A prompt the owner can paste into Gemini Neon

> You are auditing one milestone of a small Python tool built card by card by Claude. The repo is https://github.com/ngunn86/libraryai-portraits (public).
>
> 1. Read CLAUDE.md, then brain/reviews/phase-N.md (the review packet), and what it points to.
> 2. Review the branch it names. Number your findings and give each a severity (must-fix, should-fix or nit), the files and lines, the requirement IDs, and a concrete fix.
> 3. The owner's decisions (brain/decisions.md) are settled; challenge one only for a real conflict or risk, and say so plainly.
> 4. Reply with one Markdown file's content; the owner saves it as brain/reviews/phase-N-gemini.md.

## Plan reviews

**Rounds so far:** [2026-10-20-argon-round-2.md](2026-10-20-argon-round-2.md) (Gemini 4 Argon, 19 points, all merged; see its Responses). It reviewed the earlier hosted plan; the plan was rewritten on 2026-12-09 for the local tool (D-74..D-79).

### For a reviewer

1. Read `CLAUDE.md`, then the files in `brain/` in the order given in `brain/README.md`. Read the *Responses* of earlier rounds too, so accepted points aren't raised again.
2. Write **one file** named `YYYY-MM-DD-<reviewer>-round-<n>.md`. If you can't write to the repo, give the file's full content in your reply, and the owner will add it.
3. **Don't edit any other file.**
4. Number your points `<reviewer>-<n>`. For each: **Refers to** (IDs or files), **Severity** (`blocker`, `major`, `minor` or `nit`), **Problem**, **Suggestion** (quote replacement text where you can).
5. Items marked **fixed** are the owner's. Challenge them only for a real conflict or risk.
6. Most useful: contradictions between files; requirements that can't be verified; cards too large for one build step; missing failure cases; rights or licence gaps; anything that could spend money or reach the network unexpectedly.

### For Claude (merging)

- Answer every point in a `## Responses` section at the end of the review file: *accepted* (with what changed), *declined* (with why) or *for the owner* (added as a Q).
- Owner decisions go in `decisions.md`.
