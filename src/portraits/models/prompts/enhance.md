# enhance v2 (PIP-25, PIP-13)

v2 of the prototype's `prompts/enhance_keyed.md` (D-79, Neon 4.1): the same text without its flat background colour, since BiRefNet makes every cut-out (PIP-03); the background is kept natural, lightly cleaned, not replaced.

Send: the descreened working region (the whole descreened original when it's 2,000 px or less; PIP-23), as an 8-bit sRGB PNG at most 1,600 px on the long side (PIP-22), then this text. Ask for the closest available aspect ratio to the original, and the largest output up to 2K.

---

This is an old photograph of a real historical person. It will become a small black-and-white dot portrait, so the face must stay exactly theirs.

Make a faithful, subtle restoration:
- Remove printing dot patterns, film grain, scratches, dust, stains, creases and compression blocks.
- Gently clarify detail that is already there: the eyes, eyebrows, the hairline and hair texture, the lips, and the edges of the collar and clothing.
- Even out uneven fading, but keep the photograph's natural light and shadow.

Keep the following exactly as in the original, with nothing added, removed or improved:
- Identity and face shape: eye shape, nose, mouth, jaw, ears, skin texture, wrinkles and age.
- Expression, head angle, gaze direction, hairstyle and hair outline.
- Clothing and pose.
- Framing: the same position and size of the person in the picture. Do not crop, zoom, rotate, flip, extend or recentre.

Do not beautify, smooth skin, change age, open or close eyes, add teeth, add or remove glasses, jewellery or facial hair, or invent detail that cannot be seen in the original. If something is unclear, leave it soft rather than guessing.

Render the person in black and white (neutral grey, no sepia or colour tint).

Keep the background behind the person as it is in the original, natural and only lightly cleaned of the same marks: do not replace it with a flat colour, recolour, blur, brighten or extend it, and add nothing to it. Keep the outline of the hair and shoulders natural against it, with no halo, glow or sharpened edge.
