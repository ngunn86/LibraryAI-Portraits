# Imaging gotchas

- 2026-12-09 · F-39 · The parity references were made with OpenCV 5.0; the workspace has 5.1. Everything matched within tolerance; the SIFT inlier counts (2 and 6) are exact and could drift with OpenCV.
- 2026-12-09 · F-39 · Pillow warns about decompression bombs above ~89.5 MP while settings allow 100 MP; harmless, but the warning is misleading.
- 2026-12-09 · F-39 · EXIF orientation isn't applied (as in the prototype); sideways originals would miss YuNet.
- 2026-12-09 · F-42 · OpenCV's RANSAC seeds its own generator on every call, so inlier counts repeat without `setRNGSeed`.
- 2026-12-09 · F-42 · Same-photo functions take uint8 only; float pictures would fingerprint as 0.
- 2026-12-09 · F-12/F-15/F-41 · Crop tones with `interpolation="cubic"` (the prototype's), masks with linear.
- 2026-12-10 · F-56 · OpenCV 5.1's Telea inpainting gives wild values on float32 pictures; the chain uses Navier-Stokes.
- 2026-12-10 · F-56 · The scratch clean-up's tuned constants (`_SCRATCH_CONTRAST`, `_CALM_STD`, `_ALONE_SHARE`) live in `restore/chain.py`, not settings.
- 2026-12-10 · F-56 · The upscaler and BiRefNet get the descreened grey region as three channels, not colour; check on real colour originals in F-27/F-60.
- 2026-12-10 · F-21/F-39 · The targets and YuNet are found from the checkout (`parents[3]`), so the workstation install must be editable (`pip install -e`).
- 2026-12-12 · R2 C3 · `decode_image` reads JPEG, PNG, TIFF, WebP, GIF and JPEG 2000 (LoC's masters are often JP2). `crop_transform` and `working_region` raise `ValueError` for degenerate geometry; Phase 5 treats it as an unusable photograph. Resizes keep `fx`/`fy` and clamp a side to 1 px only when it would round to 0 (an explicit size shifts SIFT points).
