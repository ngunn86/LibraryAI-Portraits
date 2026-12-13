# Testing gotchas

- 2026-12-09 · F-01 · A `loopback`-marked test can reach the internet through the cloud workspace's local proxy unless `HTTP(S)_PROXY`, `ALL_PROXY` and `NO_PROXY` (both cases) are cleared; the test setup clears them.
- 2026-12-09 · F-01 · The socket guard doesn't cover subprocesses. Call `main()` in-process in tests rather than running the CLI as a subprocess, or strip the proxy variables from the child's environment.
- 2026-12-09 · all · Ruff sorts `portraits` as first-party only when told (`[tool.ruff.lint.isort] known-first-party`); tests written before that need `ruff check --fix --select I`.
- 2026-12-09 · F-51 · A locked test imports `prototype/recipe.py`, which leaves `prototype/__pycache__/` (git-ignored) after a run.
- 2026-12-10 · F-04 · With ~15 agents on two cores, a test that races two SQLite connections can hit "database is locked"; give such tests a generous busy timeout.
- 2026-12-10 · conductor · Piping a check through `tail` hides its exit code. The merge script (`card-ship`) keeps the exit code and stops on any failure.
- 2026-12-10 · F-53 · The whole suite runs with no network at all: `unshare -rn sh -c 'ip link set lo up; pytest -q'`.
- 2026-12-12 · F-13 · On Linux, a child process's `ru_maxrss` survives exec: a child started by pytest reports the larger of pytest's peak and its own (F-13's child read 1.3 GB at its first line, 0.42 GB of its own). Measure a child's own peak from `VmHWM` in `/proc/self/status` (kB), which starts fresh at exec.
