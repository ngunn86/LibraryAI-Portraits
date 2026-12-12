# Review packet: phase 3, imaging (2026-12-10)

For Gemini Neon. A review proposes; save your notes beside this file as `phase-3-gemini.md`.

## What to review

The branch `phase/3-imaging`: compare https://github.com/ngunn86/LibraryAI-Portraits/compare/phase/1-foundations...phase/3-imaging (it starts from Phase 1's settings, not Phase 2). It moves the prototype's recipe (0.5.0) into the package and adds the local enhance chain (Real-ESRGAN and BiRefNet as ONNX, tested with tiny stand-in models).

## The cards

See [phase-3-notes.md](phase-3-notes.md): F-39, F-14, F-12, F-42, F-13, F-15, F-30, F-56, F-41, and the gate F-16 (parity: figure overlap 1.000 on every version).

## How it was built and checked

As in Phase 1 ([phase-1.md](phase-1.md)).

## Look hard at

1. **Moved, not rewritten** (`src/portraits/imaging/`; STY-07): does anything differ from `prototype/recipe.py` beyond the documented choices?
2. **Decoding** (`imaging/io.py`; PIP-22, OUT-05): can a hostile or huge file crash or exhaust the machine? Are images sent to models always PNG, ≤ 1,600 px, < 5 MB?
3. **The local chain** (`restore/chain.py`, `upscale.py`, `matte.py`; PIP-25, PIP-13, PIP-03, PIP-19): is a poor copy always refused rather than blended? Is the scratch clean-up safe on clean pictures? Are model files checked and never downloaded?
4. **Same photograph** (`imaging/same_photo.py`; PIP-20, D-50): can two different photographs be merged, or one photograph kept twice?
5. **Weight:** anything heavier than the owner asked for.

## Known and already queued

- The real Real-ESRGAN and BiRefNet files are checked on the workstation (F-27); the models get grey, not colour, input.
- Held nits are in the phase notes.
