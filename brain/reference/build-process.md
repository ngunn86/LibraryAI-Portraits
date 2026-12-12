# How a phase is built (the conductor's playbook)

How Claude builds Nexus Portraits card by card (D-74): the roles, the loop for each card, branches and merging, running the tests, and the phase's close. Adapted on 2026-12-09 from Library-AI Rev1's playbook (its `brain/reference/build-process.md`, written after its phase 4), for a Python tool tested in Claude's cloud workspace. Update this page at each phase's close. The cards are in [features.md](../plan/features.md); the plan around them is in the [build plan](../plan/build-plan.md).

## The roles

One Claude session conducts. It spawns the others as fresh subagents and never writes a card's code or its locked tests itself.

| Role | Who | Writes | Brief |
| --- | --- | --- | --- |
| Conductor | the main Claude session | rulings, planning notes, the test runs, merges into the phase branch, the milestone pull request, the review packet and triage | this page |
| Test author | a fresh subagent per card | the card's acceptance tests and fixtures, locked once committed | [test-author-brief.md](test-author-brief.md) |
| Builder | a fresh subagent per card | the card's code and its own unit tests | [builder-brief.md](builder-brief.md) |
| Reviewer | a fresh subagent per card, and a second fresh one for the fix commits when the first asked for fixes | a verdict only, never code | [The reviewer](#the-reviewer), below |
| Verifier | a fresh subagent for each gate card (F-53, F-54, F-16, F-55, F-26; Phase 6's gate, F-47, is proved by its live checks) | the gate's tests, from the specs, the phase's diff and the checkout | the gate card itself |
| Gemini Neon | the owner pastes the packet in | the milestone audit | `brain/reviews/phase-N.md` |
| The workstation | the owner (nexus-ai) or the workstation's Claude Code | Phase 6's live runs, after the install | the Phase 6 cards and [handoffs/workstation.md](../handoffs/workstation.md) |

There is no check runner on the workstation and no remote reading of it: the conductor runs every check in the cloud workspace, and nothing is deployed or installed from here.

## Names

- **Card slug:** the card ID in lower case without the hyphen: `F-07` → `f07`.
- **Acceptance tests:** `tests/acceptance/test_<slug>_*.py`, each test function named `test_<slug>_…`; fixtures in `tests/fixtures/<slug>/`. Locked once committed.
- **The builder's own tests:** `tests/unit/test_<slug>_*.py`.
- **Live tests** (Phase 6 cards only): `tests/live/test_<slug>_*.py`, marked `@pytest.mark.live`.
- **Branches:**
  - `build/<card>`, e.g. `build/F-07`: one card;
  - `phase/<n>-<name>`: `phase/1-foundations`, `phase/2-teachers-sources`, `phase/3-imaging`, `phase/4-models`, `phase/5-pipeline-delivery`, `phase/6-workstation`;
  - `planning/<name>`, e.g. `planning/phase-2-rulings`: notes only;
  - `review/phase-N-gemini` (a second round: `review/phase-N-gemini-2`): the fixes for a Neon audit.
- **Worktrees:** `/home/claude/wt/<slug>` for a card's build, `/home/claude/review/<slug>` (detached) for a review, `/home/claude/check/<slug>` (detached) for the test run, `/home/claude/wt/stack` for merges into the phase branch.

## The loop for one card

1. **Tests first.** A test author writes the card's acceptance tests on `build/<card>`, from the card, the requirements it covers and the code it builds on, and commits them as "`<card>`: acceptance tests (locked)". Test authors can work ahead: several cards' tests at once, each on the phase tip. F-01 (setup) has no test author; its checks are run by the conductor.
2. **Build.** A builder builds to the locked tests and commits on `build/<card>`. If a locked test looks wrong, it writes `BLOCKED.md` at the worktree root, commits it and stops. The conductor pushes `build/<card>` (build agents never push).
3. **A locked test changes only through its test author,** after a ruling when the change goes beyond a plain mistake in the test. A ruling is one dated line in [rulings.md](../rulings.md) and, when it changes what the card must do, a dated "Ruling YYYY-MM-DD:" sentence in the card, both on a planning branch. If the original test author can't be resumed (a session restart loses some), a fresh one gets the same brief.
4. **Review.** A fresh reviewer reads the card's range of commits. A must-fix or should-fix goes back to the builder; then a second fresh reviewer reads just the fix commits (in Rev1 that second look caught a real problem every round). Nits are done at once or held for the phase's cleanup card. A fix that needs a file outside the card's `Owns` needs a ruling first (the `Owns` widened on a planning branch).
5. **Test run.** The conductor runs the checks in a clean venv on the card's final commit ([below](#running-the-tests)). The card merges only when everything passes on that commit.
6. **Merge** into the phase branch with `--no-ff` and a message that carries the evidence ([below](#merging-a-card)).

## Running the tests

On the card's final commit, in a fresh checkout and a fresh venv, so nothing from the builder's machine state leaks in:

```
set -o pipefail
git -C /home/claude/libraryai-portraits fetch origin
git -C /home/claude/libraryai-portraits worktree add --detach /home/claude/check/<slug> <sha>
cd /home/claude/check/<slug>
python3 -m venv /home/claude/venvs/check-<slug>
. /home/claude/venvs/check-<slug>/bin/activate
pip install -q -e '.[dev]'
ruff check src tests
pytest -v tests/acceptance/test_<slug>_*.py 2>&1 | tee /home/claude/evidence/<slug>-<sha7>-acceptance.txt
pytest -q 2>&1 | tee /home/claude/evidence/<slug>-<sha7>-suite.txt
```

- The card's own tests first, then the whole suite. Both must pass, and `ruff` must be clean.
- Live tests (`tests/live/`, `@pytest.mark.live`, Phase 6 only) are left out of the default run; the suite's summary shows them as deselected.
- Afterwards: `deactivate`, then `git worktree remove /home/claude/check/<slug>` and `rm -rf /home/claude/venvs/check-<slug>`.
- **If the phase tip moved** since the card started (another card merged), make the merge in `/home/claude/wt/stack` first and run the whole suite on the merge commit too, before pushing it. What lands on the phase branch is then what was tested.
- **Read the failure before acting.** In Rev1 most red runs weren't the card's code: a neighbour's fix not yet merged, a test racing a clock or a job, a shared resource another test held. Here, add a new upstream release of a package (the fresh venv takes the newest version `pyproject.toml` allows). One rerun is allowed when the failure is clearly elsewhere; say why in the merge message. A flaky test of the card's own goes back to its test author now; anyone else's goes to the cleanup card. A failure is never merged over.

## Merging a card

In `/home/claude/wt/stack`, on the phase branch:

```
git merge --no-ff build/<card> -F /home/claude/evidence/<slug>-merge.txt
git push origin phase/<n>-<name>
```

The message is the card's evidence:

```
<card>: <what it built, in one line>

Tests: clean venv on <sha7>, Python <version>
- acceptance: <N> passed (tests/acceptance/test_<slug>_*.py)
- full suite: <N> passed, <M> deselected
- ruff: clean
Review: <signed off at once | fixes asked: …; second look signed off>
Reruns: <none | one, because …>

<the acceptance run's -v lines, and the suite's summary line>

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: <the session link>
```

## Waves, stacking and conflicts

- **Waves, not one chain.** Cards whose dependencies are merged build in parallel, each on the phase tip, then merge one at a time in the cards' order. Waves are faster; their cost is conflicts in shared files.
- **A card can start before its dependency merges** by stacking it on a local merge of the phase tip and that dependency's branch. When the dependency's final version differs, merge it into the stacked branch once rather than rebasing commit by commit (a rebase replays the same conflict at every commit).
- **The shared files that will conflict:**
  - `src/portraits/config.py` (settings several cards add) and any package `__init__.py`: both sides add lines, so keep both, then sort the imports (standard library, then packages, then local);
  - migrations in `src/portraits/db/schema/`: two parallel cards both take the next number. The second to merge renames its file to the next free number before its merge, and reruns; a merged migration is never renamed or edited;
  - `tests/conftest.py`: only F-01 owns it; a card's helpers go in its own fixtures folder.
  Commands (`cli/commands/<name>.py`), registered sources (`sources/registered/<name>.py`) and prompts (`models/prompts/<name>.md`) are one file each, so they don't conflict.
- **A file a card doesn't own** goes to its owner's version in a conflict.
- After resolving, always run `ruff check src tests` and the whole suite.
- **Pushing a moved branch:** `git push --force-with-lease=build/<card>:<full sha> origin build/<card>`, never a bare force.

## The reviewer

Each reviewer is a fresh subagent that hasn't seen the work. The prompt names the card, the worktree (`/home/claude/review/<slug>`, detached at the card's final commit), the range (`<phase tip>..build/<card>`, or just the fix commits for a second look) and what to look hard at. It checks:

1. The change does what the card's `Goal` says, and meets each requirement in `Covers` ([requirements](../spec/requirements.md)).
2. Only the card's `Owns` changed, plus `tests/unit/test_<slug>_*.py`; the locked tests and fixtures are untouched (`git diff <locked commit>..HEAD -- tests/acceptance tests/fixtures/<slug>` is empty).
3. No fixed requirement, contract (`brain/contracts/`) or style rule was bent to pass a test.
4. The rules in [CLAUDE.md](../../CLAUDE.md): no keys anywhere; network only through `net/client.py` and its allowlist (SRC-01); originals only from the adopted sources; no paid or live call outside a Phase 6 live check; tests offline.
5. It's as simple as the card allows (the owner: "keep things simple"), with clear failure paths.

It answers with a verdict only: **signed off**, or a list of **must-fix**, **should-fix** and **nit**, each with file and line and why. It never edits code.

## Phase 6: on the workstation

Phase 6's cards are built in the cloud like any other: their code, and tests that run offline. Their **live** checks run on the workstation once the owner has approved the install and the workstation's planning has made it ([handoffs/workstation.md](../handoffs/workstation.md)). The owner starts them from the nexus-ai app (for a check that is a command, such as `portraits trial`), or the workstation's Claude Code runs them in the install's checkout. The output comes back to the conductor in chat, or as an empty commit on `build/<card>` whose message holds it, and the card merges with it as its evidence. Claude never installs, starts or ships anything there itself.

## The phase's close

1. **The gate.** The verifier writes the gate card's tests on a local merge of every card; they're cherry-picked onto the real phase tip once the last card merges, and the gate runs like any card.
2. **The cleanup card** (if needed). The reviews' held nits and anything the verifier raised go into one new card at the next free F-ID (added on a planning branch), with locked tests for any change of behaviour.
3. **Documentation** (Rev1's owner rule, kept here):
   - the phase's notes, `brain/reviews/phase-N-notes.md`: how it went, its rulings, what the reviews caught, the red runs that weren't a card's code;
   - this page and the two briefs, for whatever changed in the practice;
   - code gotchas in [brain/gotchas/](../gotchas/), one file per topic, each line dated with its card;
   - [status](../status.md), [decisions](../decisions.md), [open questions](../open-questions.md), the owner's inputs in the [build plan](../plan/build-plan.md) and the [release checklist](../plan/release-checklist.md); and the hand-offs ([workstation](../handoffs/workstation.md), [library-api](../handoffs/library-api.md)) when the phase changed what the other projects must do.
4. **The review packet** for Gemini Neon, `brain/reviews/phase-N.md` (the reply is saved as `phase-N-gemini.md`) (format in the [reviews README](../reviews/README.md)).
5. **Each review round:**
   - a triage, `brain/reviews/phase-N-gemini-triage.md` (round 2: `phase-N-gemini-2-triage.md`): each finding, its severity, its batch and its fix;
   - the fixes on `review/phase-N-gemini`, built like a card (a test author's failing regression tests first, locked; then the builder, the test run and a fresh review, with a second look at the fix commits), merged into the phase branch;
   - then the triage's "How it went", the round added to the phase's notes, and this page, the briefs and the gotchas updated with what it taught.
   Only the decisions that are the owner's go to the owner, briefly.
6. **The milestone pull request** from the phase branch into `main`, after the whole suite passes on the finished tip in a clean venv:
   ```
   gh pr create --repo ngunn86/libraryai-portraits --base main --head phase/<n>-<name> \
     --title "Phase <n>: <name>" --body-file /home/claude/evidence/phase-<n>-pr.md
   ```
   Its body: a plain-language summary of what now works; the cards and what each built; the test results (the suite's summary line and each card's acceptance count); the review packet and triage, linked; what's known and queued. **Phase 5's** also shows a sample of the JSON the nexus-ai app will read: the output of each `--json` command (`sync`, `survey`, `run`, `trial`, `deliver`, `poll`, `status`, `doctor`), with the exit codes (0 ok, 1 error, 2 usage, 75 busy) run against the library stand-in (F-05) on fixture data, so the workstation's planning can build the Portraits section from it. If the previous phase's pull request isn't merged yet, this phase's branch starts from that phase branch, and its pull request says it goes in after that one. The owner merges it, after the triage.
7. **The prompt for Gemini Neon,** given to the owner in chat.

## Lessons from the first night (2026-12-09/10, Phases 1–4)

- **Work ahead, then stack.** Test authors wrote later cards' tests before their dependencies merged, reading the dependencies' locked tests on their branches (`git show build/F-NN:…`) to match their names. Builders worked on a merge of their dependencies' unmerged branches. Up to about twenty agents ran at once; the limit was the conductor's merges and the workspace's two cores, not the agents.
- **Scripts for the mechanical steps** (in the conductor's workspace, `/home/claude/bin/`): `card-prep` merges the phase tip into the card's branch and fixes import order in its locked tests; `card-check` runs ruff, the card's tests and the whole suite in a clean worktree and venv; `card-ship` does both and merges only when everything passed. **Never pipe a check through `tail` without keeping its exit code**: that is how F-18 once merged on a red suite.
- **A dependency's late fix can break a dependant's locked test** (F-17's no-run refusal broke F-18's cloud test). Run the whole suite on the merge commit, and when a card's fix changes behaviour others rely on, check the dependants' tests before merging it.
- **Second looks pay.** Three cards needed a third round (F-01, F-07, F-35); on F-07 a ruling that listed every case ended the back-and-forth faster than another round.
- **Verifiers find cross-card bugs** (F-54 found held originals turning refused; F-55 found steps that can't go to the cloud). Give the gate's verifier the phase's notes so far.
- **Hand-made recordings** stand in for the sources while the workspace can't reach them; each fixture README lists what to check at the real recording.
- **Load:** with many agents on two cores, timing-sensitive tests can flake (F-04's migration race). One rerun is allowed when the failure is clearly elsewhere; say so in the merge message.

## Lessons from the milestone review's fixes (2026-12-10/11)

- **Fix a review in batches, built like cards:** a batch is a set of findings with its own `Owns`; tests first, builder, fresh review, second look on fix commits, full suite before the merge. Batches that share a file, or whose changes meet in a test, go one after another (the triage lists the order).
- **Licence and spend code get a second reviewer** even when the first signs off on the builder's report: four of fourteen batches had real problems after "done", two of them false accepts.
- **Memory caps the parallelism:** about six agents running targeted tests plus one full suite on two cores and 7 GB. Builders and reviewers run their own and related tests; the conductor runs the full suite once per merge.
- **Phase branches that were merged into each other confuse GitHub's merge check** (several merge bases read as a conflict, though git merges them cleanly). Before a milestone pull request is merged, merge `main` into its phase branch so it has one merge base.

## Lessons from Phase 5 (2026-12-12)

- **The merge is the bottleneck once the suite is large.** At about 2,370 tests the clean-venv suite took 9–15 minutes on two cores, so twelve merges took most of the session while builders waited. Keep merges in a background queue (one `card-ship` after another), and use the wait to review and stack the next cards.
- **Most rulings come where two cards' locked tests meet** (a stand-in kind clashing with the real one, a spy on a function the nightly can't call, a file one card rewrites and another expected untouched). Ask each test author to name the other cards their tests lean on; rule once, and let the owning test author make the change on the branch that needs it.
- **Whole-repo scans in old gates** (F-54's recordings) catch later cards' fixtures; scope them to what their name says when they do.
- **Test worlds log differently from the real CLI** (`SilentLog` vs the `portraits` logger): any test that scans "every log line" reads both.

## Planning rounds

Notes-only changes (rulings, cards, decisions) go on `planning/<name>` and merge into `main` by Claude once written, since their decisions were made in chat; Claude says so in chat. Then merge `main` into the open phase branch, so the cards there match. Claude never pushes a card straight to `main`, never merges a milestone and never deploys; the owner can have any merge reverted.
