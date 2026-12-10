# brain/: the project's notes

These notes hold everything the project knows: what to build, why, what's settled and what isn't. They're written so that a person, a reviewing agent and the Claude sessions that build the tool can all work from them without this chat.

## Reading order

1. [status.md](status.md): where things stand right now.
2. [decisions.md](decisions.md), from **D-74 to D-79** (2026-12-09): the current direction. Claude builds it; it runs locally on the AI workstation; portraits are pushed to the library as packages; the nexus-ai app is the interface; Python; local models first.
3. [brief/brief-v2-2026-10-19.md](brief/brief-v2-2026-10-19.md): the owner's brief. Decisions D-24 onwards extend and in places replace it (hosting, delivery, the stack).
4. [spec/requirements.md](spec/requirements.md): the requirements, with IDs. This is what gets built.
5. [spec/architecture.md](spec/architecture.md): the local tool's structure. The contracts with the library are in [contracts/](contracts/): the delivery package (`portraits-package.*`) and the decisions outbox (`portraits-outbox.*`).
6. [plan/build-plan.md](plan/build-plan.md), then [plan/features.md](plan/features.md): how it gets built, card by card. How a card is built: [reference/build-process.md](reference/build-process.md) and the briefs beside it.
7. [open-questions.md](open-questions.md): what's still open.
8. [handoffs/](handoffs/): what the other projects adopt: [workstation.md](handoffs/workstation.md) (the install, for the workstation's planning) and [library-api.md](handoffs/library-api.md) (receiving packages and serving the outbox, for Rev1).
9. [tracker.md](tracker.md) and [topics/](topics/) for the earlier planning topics and their longer discussions (hosting, versions, records, sources).

Other folders: [reviews/](reviews/) (outside reviews and milestone audits), [history/harness/](history/harness/) (the retired Coding Harness files, D-74), and [rulings.md](rulings.md) and [gotchas/](gotchas/) (written during the build by the conductor).

## Conventions

### Status words (used on requirements and contract fields)

| Word | Meaning |
|---|---|
| **fixed** | Settled by the owner (a brief or a decision). Don't change it without the owner. |
| **proposed** | Claude's choice (the owner delegates technical choices); build as written; the owner can veto. Open to challenge. |
| **open (Q-nn)** | Needs a decision; see that question. |
| **withdrawn** | No longer applies; kept so the ID is never reused. Says when and by which decision. |

### Origins (where a requirement came from)

| Code | Source |
|---|---|
| B2 | Brief, second edition (2026-10-19), the current brief |
| B1 | Brief, first edition (2026-10-17), superseded where B2 differs |
| C | Claude's proposals (2026-10-17 onwards) |
| D-nn | A decision in `decisions.md` |
| PORT-nnn | A `tool`-tagged line of Library-AI---Rev1's portrait spec, still to be reconciled (requirements §10) |

### ID groups

| Prefix | Area | File |
|---|---|---|
| SCOPE | What's in and out | spec/requirements.md |
| IN | Inputs: the teacher list, the library's decisions and requests, examples, settings, keys | spec/requirements.md |
| SRC | Sources, rights, matching, original records | spec/requirements.md |
| STY | The portrait style | spec/requirements.md |
| PIP | The per-teacher pipeline, models, checks and failure policy | spec/requirements.md |
| OUT | Output: the portrait's files and record, storage, delivery packages, the decisions poll | spec/requirements.md |
| RUN | Running: the workstation install, the nexus-ai interface, schedule, queue, spend, sharing the worker card, backups, commands, security | spec/requirements.md |
| TRI | The trial | spec/requirements.md |
| AC | Project acceptance (done when) | spec/requirements.md |
| F | Features (cards), in build order | plan/features.md |
| O | Inputs only the owner can supply | plan/build-plan.md |
| R | Risks | plan/build-plan.md |
| D | Decisions | decisions.md |
| Q | Open questions | open-questions.md |
| T | Planning topics | tracker.md |
| HT | The harness's throwaway-test requirements (retired, D-74) | history/harness/harness-throwaway-test.md |

### Editing

- Edit in place. Keep IDs stable (see CLAUDE.md, rule 2).
- When a question is settled:
  1. move the answer to `decisions.md`, with the date and who decided;
  2. mark the question *resolved → D-nn*;
  3. update the requirement's status.
- When a decision changes what the workstation or the library must do, update the matching hand-off with a change-log line (CLAUDE.md, rule 7).
- Reviews go in `reviews/` (see [reviews/README.md](reviews/README.md)), never as direct edits to the spec.
