# F-45 fixtures: a fake library outbox, outbox items, linked sources

**Everything here is hand-made; nothing is recorded.** The library's outbox doesn't exist yet
(Rev1 hasn't adopted the contract), and the workspace's proxy blocks the sources' hosts, so:

- `f45_helpers.py`'s `FakeOutbox` is a small HTTP server on `127.0.0.1` (port 0, the port it
  kept) that answers `GET /api/v2/portraits/outbox` by the outbox contract
  (`brain/contracts/portraits-outbox.schema.json`): pages oldest first, `next_cursor`, `more`,
  401 `key_off` without the key, and on demand 403, 410 `cursor_too_old` or a repeated page.
  F-06's real client reaches it through `LibraryTransport`, which carries requests for the
  library's made-up host (`https://library.f45.test`, set as `library.api_base`) to that port.
  F-05 builds the reusable library stand-in later; this one is only for F-45's tests.
- Outbox items are built by `item()` with made-up ids `lib-f45-<n>` and cursors `<n>` (six
  digits), in the contract's form.
- The portraits the decisions act on are published by F-24's `publish_portrait` from F-24's
  fixtures (`tests/fixtures/f24/f24_helpers.py`, read-only) and packaged by F-58's
  `make_packages`.
- The requests that draft use F-23's stub world (`tests/fixtures/f23/world.py`, read-only).
  `NoteModels` answers the `note_kind` step from F-57's canned answers
  (`tests/fixtures/f57/canned_answers.json`, read-only) plus three notes of this card's own,
  written by hand in the same shape, and hands every other step to F-23's stub client.
- The registered sources are fake modules written by `install_sources` into the test's own
  folder (F-11's way); their `fetch_by_id` answers from `LINKS`, filled by each test with the
  F-23 world's candidates (`linked_candidate`, `matched_by` `owner_link`). The links pasted in
  the `try_link` tests (Commons titles, LoC ids such as `2004672143` and `cph.3c12345`, the
  Wellcome id `a2b3c4d5`) are made up in SRC-04's forms; none is ever fetched.
- The portraits key is built at run time (`portraits_key()`); no secret-shaped literal is kept.
