# compare v2 (TRI-08, F-29)

Send: (1) the owner's hand-made portrait; (2) the tool's portrait of the same person from the same original, both on the library's dark page colour. Then this text. Ask for JSON only.

---

Image 1 is a hand-made reference portrait. Image 2 was made by a program trying to match its style. Would a reader see them as the same style and the same likeness? Score the match from 1 (not alike) to 5 (as good as image 1), and give pass or fail (pass means 4 or 5). Small differences in framing and in the exact dots are expected; judge the overall look: dot size and texture, contrast, the outline's weight and placement, and the likeness.

Answer only with JSON: {"pass": true|false, "score": 1-5, "differences": ["short phrases"], "notes": "one sentence"}
