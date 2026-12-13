# BLOCKED: review batch D2 (three locked/other tests contradict the accepted fixes)

Every finding's fix is built and committed. Four tests still fail; each needs a ruling, since
none is a file D2's builder may edit.

## 1. `test_d2_sources.py::test_d2_loc_search_leaves_out_the_jp2_only_item_and_no_candidate_is_jp2` (locked, D2)

Line 121 compares a **sorted** list with a literal that isn't sorted:

```python
assert sorted(urlsplit(u).path for u in items) == [f"/item/{JP2_ONLY}/", f"/item/{MIXED}/"]
```

`JP2_ONLY` is `9990002002` and `MIXED` is `9990002001`, so `sorted()` always gives
`['/item/9990002001/', '/item/9990002002/']`: the test can't pass whatever the code does. The
code reads both items once each, as the test means (the actual list is exactly the two paths).
Proposed: swap the literal to `[f"/item/{MIXED}/", f"/item/{JP2_ONLY}/"]` (the D2 test author).

## 2. C2's untitled Commons file (locked, C2), against Neon 5.13

- `test_c2_credit_refusal.py::test_c2_commons_an_untitled_cc_file_from_an_owner_link_is_refused`
- `test_c2_credit_refusal.py::test_c2_the_survey_no_longer_counts_an_uncreditable_commons_file[File:C2 untitled CC BY.jpg]`

Both expect `File:C2 untitled CC BY.jpg` (CC BY with its link, no `ObjectName`) refused for want
of a credit line. Under 5.13 (accepted, and D2's own locked test says so: "with the title it gets
one") the file takes its title from its file name (`C2 untitled CC BY`), so it can be credited
and comes back `tier2`. The CC_NO_LINK case of the survey test still passes.
Proposed: C2's test author drops the UNTITLED cases or changes them to expect `tier2` with the
file-name title in the credit (as the 2026-12-12 ruling already did for F-09's Unity Farm file).

## 3. F-09's builder unit test (not locked, outside D2's Owns)

`tests/unit/test_f09_edges.py::test_f09_fetch_by_id_of_an_allowed_file_without_a_title_has_no_credit`
expects `File:Untitled portrait.jpg` (public domain, no `ObjectName`) refused with no title and
no credit. Under 5.13 it gets the title `Untitled portrait` and a credit, at tier 1.
Proposed: rule that D2's builder (or the conductor) changes it to expect tier 1, title
`Untitled portrait`, a credit starting with it, and still no preview request (the file fits).
