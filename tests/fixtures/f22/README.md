# F-22 fixtures: `doctor` and `status`

**The recorded responses are hand-made, not recorded.** On 2026-12-12 the test author's workspace could not reach the sources' hosts, GitHub, the library or `openrouter.ai` (its network proxy refuses them), so they were written by hand from each service's documented answer shapes, with made-up ids (`Q9900002201` and up, LoC item `2299000001`, Wellcome image `f22aaaaa`, the library item `lib-f22-000043`) and the made-up library host `library.f22.test`. `doctor` only needs a 2xx answer from each; nothing in them is read as data except OpenRouter's model ids and the outbox page (which must not be applied).

When the workstation can make real recordings, replace these (a ruling in `brain/rulings.md` first, since the tests are locked).

## Files

- `record.json`: `{"card", "made", "urls"}`; `urls` is every request `doctor --network` makes outside loopback (the forms are fixed in `tests/acceptance/test_f22_doctor.py`'s docstring).
- `recorded/*.json`: one response each, in F-08's format: `url`, `status`, `headers`, and the body as `json`. The file name doesn't matter; the URL does (matched on F-06's `normalise_url`).
- `f22_helpers.py`: the install in the test's folder (`make_install`), the stand-in llama-server and ComfyUI on loopback (`StandInServer`, port 0), `RoutingTransport` (loopback for real, the rest from `recorded/`), spies, snapshots, the fixture database for `status` (`fill_status_db`) and the check against F-59's schemas (`validate_answer`). It imports F-56's tiny ONNX stand-ins (`tests/fixtures/f56/f56_helpers.py`) read-only.

| Recording | Check |
|---|---|
| `wikidata-siteinfo.json` | `network.wikidata` |
| `commons-siteinfo.json` | `network.commons` |
| `loc-photos.json` | `network.loc` |
| `wellcome-images.json` | `network.wellcome` |
| `github-authors.json` | `network.github` (F-31's contents URL of `authors.csv`) |
| `library-outbox.json` | `network.library` (`after=000042&limit=1`; one approve item that must not be applied) |
| `openrouter-models.json` | `network.openrouter` (the committed cloud model ids) |
