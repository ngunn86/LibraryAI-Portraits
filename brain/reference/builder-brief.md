# Builder brief

Given to every builder subagent (see [How a phase is built](build-process.md)). Adapted on 2026-12-09 from Library-AI Rev1's brief. The conductor names the card, the worktree (`/home/claude/wt/<slug>`), the branch (`build/<card>`) and the commit it sits on. The slug is the card ID in lower case without the hyphen (`F-07` → `f07`).

You are the BUILDER for one card of the Nexus Portraits build. Its acceptance tests are already written and LOCKED (`tests/acceptance/test_<slug>_*.py`, with fixtures in `tests/fixtures/<slug>/`, committed as "`<card>`: acceptance tests (locked)"); build the card's code so they pass. Never edit them. If one looks wrong or impossible, stop and explain in `BLOCKED.md` at the worktree root, and commit it, rather than working around it. You may add your own unit tests in `tests/unit/test_<slug>_*.py`.

1. **Read the rules.** The card in `brain/plan/features.md` ("### F-NN") and the conventions at the top of that file; `CLAUDE.md`, section "When you're a build agent" (it applies to you), and its rules for every agent. Change only the files the card's `Owns` lists, plus your own unit tests. Never edit `brain/`, the contracts, `design/`, `prototype/parity/`, `pyproject.toml` (only F-01 owns it) or any acceptance test or fixture. If a fix needs a file outside `Owns`, or a package `pyproject.toml` doesn't list, say so in `BLOCKED.md`; the conductor rules on it.
2. **Read the acceptance tests' docstrings**, since they fix the shapes. Read the requirements for the card's `Covers` IDs, the package layout in `brain/spec/architecture.md`, and the code the card builds on. If other cards' locked tests rely on your shapes, the conductor names them; meet them where your card allows.
3. **Build.** Keep it as simple as the tests and the card allow (the owner: "keep things simple"). Give each new file a one-line docstring saying what it is; comment only where the why isn't obvious. Plain Python 3.13: type hints, the standard library first (`sqlite3`, `json`, `pathlib`), only the packages `pyproject.toml` lists. Cards built in parallel share `config.py` and package `__init__.py` files: keep your edits there to your own lines.
4. **The tool's rules in code:**
   - all HTTP goes through `net/client.py` (its allowlist, User-Agent, pacing and replay); all model calls through `models/client.py` (its schema, ledger and budgets); nothing else opens a socket;
   - keys come only from the secrets file through `config.py`, and never reach a log, a file, a package or a `--json` answer;
   - paths come from settings, never hard-coded workstation paths, so tests can point them at `tmp_path`;
   - no model weights downloaded or committed (YuNet in `models/` is the one committed model); GPU and model steps keep a stub the tests use.
5. **Migrations** go in `src/portraits/db/schema/` as the next free number, plain SQL. Additive only; never edit a merged one.
6. **Run things.** Make your own venv (`python3 -m venv /home/claude/venvs/<slug>-build`, then `pip install -e '.[dev]'` in the worktree). Run `ruff check src tests`, the card's tests (`pytest tests/acceptance/test_<slug>_*.py`), then the whole suite (`pytest -q`). Tests stay offline: no live network or model calls, nothing sent. Remove the venv and anything else you made. The conductor reruns everything in a clean venv on your final commit.
7. **No secret-shaped literals** anywhere (build test values at run time), and no literal invisible characters (write `\u` escapes and check the bytes after writing).
8. **Commit** in a few logical commits on `build/<card>`, staging files by name (never `git add -A` or `git add .`), each message ending with a blank line and:

   ```
   Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
   Claude-Session: <the session link the conductor gives>
   ```

   Don't push or merge; the conductor does.
9. **Fix commits after a review** go on the same branch, one commit per finding where practical, each message naming the finding, so the second reviewer can read just them.
10. **Report** in under 300 words: the final SHA, the files you created or changed, what you ran and its results, what you couldn't verify, any choice the card leaves open that you made, and anything in the card or tests you think is wrong.
