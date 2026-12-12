# Source gotchas

- 2026-12-09 · all · The cloud workspace's proxy blocks Wikidata, Commons, the LoC and Wellcome: every recorded response so far is hand-made, with made-up ids. Each fixture README lists what to check at the real recording.
- 2026-12-09 · F-06 · Source GETs are cached 7 days in `<work>/http-cache/` (nothing prunes it); full originals skip it (`get(cache=False)`, F-11).
- 2026-12-09 · F-31 · GitHub's contents answer has no commit id; the file's blob `sha` stands in.
- 2026-12-09 · F-07 · Negated or hedged public-domain statements are refused; a refusal is the safe direction for odd wording.
- 2026-12-10 · F-34 · On Wellcome a 404 on one image record ends that teacher's Wellcome search (held for cleanup).
- 2026-12-10 · Neon B2b · Licence text is judged by allowlist, not by bad words: after LoC's "No known restrictions on publication" only its rights-page pointer, the no-renewal note and punctuation may follow; Unicode dashes are normalised first; "?" hedges a clause. A word list can't close SRC-02's "anything else is refused".
- 2026-12-10 · Neon B2a · The allowlist reads URLs with httpx's own parser and sends the same string; the client has `trust_env=False`, so proxy variables are ignored.
- 2026-12-12 · R2 C1/C2 · Every licence path is an allowlist now: public-domain free text, CC statements (full known forms only, after NFKC; other alphabets refused) and LoC's advisory tail. A candidate whose credit line can't be built is refused before any preview or info.json is fetched.
