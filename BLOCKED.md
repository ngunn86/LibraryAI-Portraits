# BLOCKED: F-28, one locked side-by-side test's fixture

`tests/acceptance/test_f28_side_by_side.py::test_f28_the_side_by_side_gives_per_step_inputs_both_answers_agreement_and_verdict`
fails, and I think the fixture is at fault, not the code. Everything else in F-28's tests
passes: 23 of 24.

**What happens.** The test's world makes `ha-copy` at `scale=0.7` from the third photograph
(`ha-one`, 466 x 616). Its face box comes out 89.7 px wide in the 326 px original (measured from
F-23's world: box x 118.2 to 208.0). F-18's pre-check checks the width against `min_face_px`
(90), using the source's width and height as the docstring says. So the local pre-check fails
`04-hal-sbs` with "the face is 90 px wide in the original, under min_face_px (90)". The docstring
says draft checks and enhance items are made only for "every item the local pre-check passed",
so the test gets 6 of each instead of the 7 it expects. Its assertions on `draft_check`
(7 compared), `enhance` (7 items) and the cloud copies (every survey key) fail.

`em-copy`, built the same way in the trial's test, passes because its photograph is the fourth
in that world (474 px wide), so its face is about 91 px.

**Checked.** In a scratch copy of the test (not committed) I gave `ha-copy` a slightly wider face
(`face_frac=[0.36, 0.238, 0.64, 0.548]`, so 91 px). With that change, the side-by-side tests all
pass against this build.

**Possible fixes for the test author** (any one would do):
- `scale=0.75` for `ha-copy`;
- a `face_frac` on it, as above;
- put `hal-sbs` after a teacher, so its photograph is wider.

The code is committed as built. Nothing outside F-28's `Owns` was changed.
