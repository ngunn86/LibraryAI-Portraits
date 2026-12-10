# F-07 fixtures: rights statements

`rights_strings.json` holds 50 rights statements, each with the class F-07 must give it (`tier1`, `tier2`, `held` or `refused`) and, for the allowed ones, its `licence_kind` (the package contract's words). `test_f07_licences.py` reads it in place.

## Hand-made, not recorded

The card asks for a recording (`python -m portraits.net.record F-07`, about 40 real Commons, LoC and Wellcome records). On 2026-12-09 the test author's workspace could not reach `commons.wikimedia.org`, `www.loc.gov` or `api.wellcomecollection.org` (the session's proxy refused them, HTTP 403), and F-06's `record.py` isn't built yet. So:

- **every entry is hand-made** (`"hand_made": true`), written from the documented fields each source gives its rights in:
  - Commons: `imageinfo` `extmetadata.LicenseShortName` (several for a dual-licensed file) and `LicenseUrl`;
  - LoC: the item's `rights_advisory` text (JSON API, `fo=json`);
  - Wellcome: the catalogue API's `license` object on an item's location (`label` and `url`);
- there is **no `record.json` and no `recorded/` folder**: no real record ids were checked, so none are claimed.

When a session can reach the hosts, the conductor may record real records and add their strings to the table (a ruling, since the test is locked); every class here should stay as it is.

## Fields

| Field | Meaning |
|---|---|
| `source` | `commons`, `loc` or `wellcome` |
| `field` | the source field the statement imitates |
| `statements` | the rights statements as the source gives them (`RightsEvidence.statements`) |
| `licence_url` | the licence link as given, or null (`RightsEvidence.licence_url`) |
| `expected` | `tier1`, `tier2`, `held` or `refused` (`LicenceVerdict.status`) |
| `licence_kind` | for `tier1` and `tier2`: `public_domain`, `cc0`, `no_known_restrictions`, `cc_by` or `cc_by_sa`; null otherwise |
| `note` | why the entry is there |
