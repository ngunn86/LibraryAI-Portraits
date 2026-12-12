# Phase 3 notes: imaging (2026-12-09/10)

See [phase-1-notes.md](phase-1-notes.md) for how the night ran.

## What was built

The prototype (recipe 0.5.0) was **moved into the package**, not rewritten (STY-07).

| Card | Built | Acceptance tests |
|---|---|---|
| F-39 | `imaging/io.py` (safe decoding, viewing copy, model image under 5 MB), `imaging/ops.py` (the prototype's OpenCV calls), `imaging/yunet.py` (checksum-checked) | 79 |
| F-14 | Tone and halftone | 10 |
| F-12 | Face landmarks and the crop | 25 |
| F-42 | Same photograph or different (fingerprint, SIFT with the mirror, RANSAC) | 11 |
| F-13 | Descreen and the edge-preserving blur | 11 |
| F-15 | Mask, code outline, master, cut-out limits | 45 |
| F-30 | The enhanced copy: alignment, drift check, blend, `copy_in_frame` | 31 |
| F-56 | The local enhance chain (descreen, scratch clean-up, Real-ESRGAN, BiRefNet, align, drift), with stand-in models in tests | 19 |
| F-41 | Black-and-white, 500 px, and `render_portrait` | 24 |
| F-16 | Gate (verifier): parity with the prototype | 23 |

Suite on the gate: 513 passed.

## Parity

On all three examples, at the automatic crop and the owner's framing, all four versions match the prototype: **figure overlap 1.000, mean alpha difference at most 2.5e-07, 109.98–110.03 dots across**. The largest single-pixel difference anywhere is 16/255. With `dots_across` set to 112 the check fails, so it isn't a rubber stamp.

## What the reviews caught

- F-42: float pictures fingerprinted as 0, which would have merged different photographs.
- F-30: the step that puts the enhanced copy into the frame (`copy_in_frame`) existed only in a test helper.
- F-41: a copy aligned to another region could be blended out of place.
- F-56: the card's scratch rule alone painted over eyes and mouths (17% of Cady's pixels); two extra conditions keep the examples untouched.

## Red runs that weren't the card's code

None.
