# AGENTS.md

Every agent working in this repo (Codex, Gemini, Claude or any other) follows **[CLAUDE.md](CLAUDE.md)**. Read it first; it is the single source of working rules for this project.

## When you're a build agent

The build is run by a Claude session (the conductor), which gives each card to a fresh test author, builder and reviewer (`brain/reference/build-process.md`). If your prompt says you're one of them, CLAUDE.md's planning rules (reading the notes in order, recording decisions, updating status) don't apply to you. Read what your brief names, and any other file you need; change only the files your card's `Owns` lists (for a test author, the card's acceptance tests in `tests/acceptance/` and their fixtures); never edit `brain/`, the cards, the contracts or any other protected path (CLAUDE.md, "When you're a build agent"); commit only to the card's branch, and only when your prompt asks; never merge, deploy or install anything. If a spec or a test looks wrong, stop and explain in `BLOCKED.md`. As a reviewer (including a milestone audit), you change nothing.
