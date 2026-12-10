# F-31 fixtures: the teacher list through GitHub

**The Wikidata responses are hand-made, not recorded.** On 2026-12-09 the test author's workspace could not reach `www.wikidata.org` (its proxy refuses the host). F-31's card asks for no recording anyway: its test data is a GitHub contents response made by hand. The Wikidata answers are only there so that F-08's `check_id` can check the list's ids. They follow F-08's documented request forms and file format (see `tests/fixtures/f08/README.md`), with **made-up ids** (`Q99000031xx`, `n800031xx`).

## Files

- `authors_f31.csv`: the real `authors.csv` header plus the optional `wikidata_qid` and `lcnaf_id` columns (D-60), with 13 rows: 10 active teachers, 1 active row with an unreadable date (row 13), 1 excluded and 1 proposed row.
- `github_contents_authors.json`: GitHub's own answer to `GET /repos/{owner}/{repo}/contents/collection/authors.csv` for that file: base64 `content` with a line break every 60 characters, `encoding` `base64`, and `sha` (the file's real git blob id, `git hash-object authors_f31.csv`). The `url`, `git_url` and `_links` use the made-up owner `f31-owner`.
- `recorded/*.json`: Wikidata answers in F-08's format (`url`, `status`, `headers`, `json`), for F-08's item request and its `haswbstatement:P50` works search:

  | Item | List row | What it tests |
  |---|---|---|
  | Q9900003101 | Charles Fillmore, 1854-1948 | a good id: accepted, eligibility `qid` |
  | Q9900003103 | Wrong Years, 1850-1920 | Wikidata says 1820-1890: refused, `years_disagree` |
  | Q9900003104 | Not A Person | an organization: refused, `not_human` |
  | Q9900003199 | Gone Missing | a missing item: refused, `not_found` |

- `record.json`: the Wikidata URLs above, in F-08's form, for a real recording later.
- `f31_helpers.py`: the tests' helpers: `Transport` (an `httpx.MockTransport` answering GitHub's contents path and the recorded Wikidata files, keeping every request), `contents_response()` (GitHub's format for any CSV text or bytes), a fake clock for F-06's client, the secrets file with a fake token built at run time, CSV edits, and table snapshots. Every name taken from F-06 and F-51 is in this one file.

When the workstation can record Wikidata, replace the hand-made files, then have the test author update the ids (a ruling in `brain/rulings.md` first, since the tests are locked).
