# Source gotchas

- 2026-12-09 · all · The cloud workspace's proxy blocks Wikidata, Commons, the LoC and Wellcome: every recorded response so far is hand-made, with made-up ids. Each fixture README lists what to check at the real recording.
- 2026-12-09 · F-06 · Source GETs are cached 7 days in `<work>/http-cache/` (nothing prunes it); full originals skip it (`get(cache=False)`, F-11).
- 2026-12-09 · F-31 · GitHub's contents answer has no commit id; the file's blob `sha` stands in.
- 2026-12-09 · F-07 · Negated or hedged public-domain statements are refused; a refusal is the safe direction for odd wording.
- 2026-12-10 · F-34 · On Wellcome a 404 on one image record ends that teacher's Wellcome search (held for cleanup).
