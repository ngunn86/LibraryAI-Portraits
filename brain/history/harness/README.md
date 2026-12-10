# Retired: the Coding Harness files

These files planned how the owner's autonomous Coding Harness would build Nexus Portraits as its first project, and how the tool would be hosted on Northflank for it. They were retired on **2026-12-09 by D-74** (Claude builds the tool directly, the way it builds Library-AI Rev1) and **D-75** (the tool runs locally on the AI workstation, not on a web server). They are kept, unchanged, for the record. **Nothing here applies to the build any more.**

| File | What it was | Where it lived |
|---|---|---|
| `harness.yaml` | The harness's settings for this project (format 1): cards, protected paths, commands, limits, Northflank deploys | repo root |
| `Coding Harness Instructions.md` | What the harness required of this project, written by the harness chat (D-65) | repo root |
| `Harness Setup Guide.md` | The owner's setup steps for the harness on this project | repo root |
| `harness-throwaway-test.md` | What the harness's throwaway test app had to rehearse for this project (hosting, deploys, jobs, data, secrets) | `brain/handoffs/` |
| `harness-questions.md` | This project's answers to the harness chat's instructions, and its twelve questions (answered in D-71) | `brain/handoffs/` |

**What replaced them:**
- **How it's built:** Rev1's process, copied into [../../reference/](../../reference/) (the playbook and the test author's and builder's briefs), with the cards in [../../plan/features.md](../../plan/features.md).
- **Where it runs:** the workstation install, handed to the workstation's planning in [../../handoffs/workstation.md](../../handoffs/workstation.md).

The harness chat's own notes (its HD- decisions) are in its repo; the decisions here that came from it (D-62..D-66, D-69, D-71..D-73) are marked superseded by D-74 and D-75 in [../../decisions.md](../../decisions.md).
