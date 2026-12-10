"""Checks the two delivery contracts (OUT-15, OUT-16; D-76), offline.

- portraits-package.schema.json: "nexus portraits package 1" (manifest.json) and its answer document
- portraits-outbox.schema.json:  "nexus portraits outbox 1" (GET /api/v2/portraits/outbox)

Both schemas must be valid JSON Schema 2020-12, every sample must pass (schema and the cross-field rules below),
and every payload in REFUSED must be refused. Run from anywhere:

  python3 brain/contracts/check_contracts.py

Needs the jsonschema package (4.18 or later). Prints one line per failure and a summary; exits 1 on any failure.
Replaces check_api.py (withdrawn with the portraits API, D-76).
"""
import copy
import json
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from jsonschema import Draft202012Validator, FormatChecker

HERE = Path(__file__).resolve().parent
PACKAGE_SCHEMA = json.loads((HERE / "portraits-package.schema.json").read_text())
OUTBOX_SCHEMA = json.loads((HERE / "portraits-outbox.schema.json").read_text())
PACKAGE_SAMPLE = json.loads((HERE / "portraits-package.sample.json").read_text())
OUTBOX_SAMPLE = json.loads((HERE / "portraits-outbox.sample.json").read_text())

for schema in (PACKAGE_SCHEMA, OUTBOX_SCHEMA):
    Draft202012Validator.check_schema(schema)


FORMATS = FormatChecker()


@FORMATS.checks("date-time", raises=ValueError)
def _date_time(value):
    # RFC 3339 with a zone, checked without extra packages
    if not isinstance(value, str):
        return True
    if "T" not in value or not (value.endswith("Z") or value[-6] in "+-"):
        raise ValueError("needs a date, a time and a zone")
    datetime.fromisoformat(value.replace("Z", "+00:00"))
    return True


@FORMATS.checks("uri", raises=ValueError)
def _uri(value):
    if not isinstance(value, str):
        return True
    parts = urlsplit(value)
    if parts.scheme not in ("https", "http") or not parts.netloc or " " in value:
        raise ValueError("needs an http(s) address")
    return True


def validator(schema, pointer=None):
    if pointer:
        schema = dict(schema, **{"$ref": pointer})
        for key in ("type", "required", "additionalProperties", "properties", "title", "description"):
            schema.pop(key, None)
    return Draft202012Validator(schema, format_checker=FORMATS)


V = {
    "manifest": validator(PACKAGE_SCHEMA),
    "answer": validator(PACKAGE_SCHEMA, "#/$defs/answer"),
    "outbox": validator(OUTBOX_SCHEMA),
    "error": validator(OUTBOX_SCHEMA, "#/$defs/error"),
}

ADAPTATIONS = {"white-1000", "white-500", "bw-1000", "bw-500", "enhanced", "mask"}


def same_teacher(teacher_id, portrait_id):
    return portrait_id is None or portrait_id.startswith(teacher_id + "-") and portrait_id[len(teacher_id) + 1:].isdigit()


def package_version(portrait_id, package):
    """N from <portrait_id>-v<N>, or None when the package isn't one of this portrait's."""
    head = portrait_id + "-v"
    rest = package[len(head):] if package.startswith(head) else ""
    return int(rest) if rest.isdigit() and not rest.startswith("0") else None


def cross_manifest(m):
    """Rules a JSON Schema can't say. Returns a list of problems."""
    out = []
    p, t, files = m["portrait"], m["teacher"]["teacher_id"], m["files"]
    roles = [f["role"] for f in files]
    names = [f["name"] for f in files]
    if len(set(roles)) != len(roles):
        out.append("a role appears twice")
    if len(set(names)) != len(names):
        out.append("a file name appears twice")
    if not same_teacher(t, p["portrait_id"]):
        out.append("portrait_id is not <teacher_id>-<n>")
    for field in ("replaces", "replaces_waiting"):
        if p[field] is not None and (not same_teacher(t, p[field]) or p[field] == p["portrait_id"]):
            out.append(f"{field} must name another portrait of the same teacher")
    version = package_version(p["portrait_id"], m["package"])
    if version is None:
        out.append("package is not <portrait_id>-v<N>")
    elif version == 1 and m["supersedes"] is not None:
        out.append("a first package (v1) supersedes nothing")
    elif version > 1 and m["supersedes"] != f"{p['portrait_id']}-v{version - 1}":
        out.append("a re-issue (v2 on) supersedes the same portrait's previous version, <portrait_id>-v<N-1>")
    credit = m["source"]["credit"]
    for f in files:
        if f["role"] in ("original", "original-view") and (f["credit"] != credit or f["licence"] != m["source"]["licence"]):
            out.append(f"{f['name']}: the original's files carry the source's own licence and credit (SRC-11)")
        if f["role"] in ADAPTATIONS and not f["credit"].endswith("adapted from: " + credit):
            out.append(f"{f['name']}: an adaptation's credit ends 'adapted from: <the original's credit>' (SRC-11)")
    if ("enhanced" in roles) != (p["made_with"]["enhance_route"] != "none"):
        out.append("enhanced.png is present exactly when enhance_route is not none")
    if p["enhanced_used"] and "enhanced" not in roles:
        out.append("enhanced_used without enhanced.png")
    return out


def cross_answer(a):
    out = []
    for field in ("portrait_id", "result_portrait_id"):
        if not same_teacher(a["teacher_id"], a[field]):
            out.append(f"{field} is not a portrait of {a['teacher_id']}")
    return out


def cross_outbox(page):
    out = []
    items = page["items"]
    ids = [i["id"] for i in items]
    if len(set(ids)) != len(ids):
        out.append("an item id appears twice")
    cursors = [i["cursor"] for i in items]
    if cursors != sorted(cursors) or len(set(cursors)) != len(cursors):
        out.append("items are not oldest first by cursor")
    if items and page["next_cursor"] != cursors[-1]:
        out.append("next_cursor is not the last item's cursor")
    for i in items:
        if not same_teacher(i["teacher_id"], i["portrait_id"]):
            out.append(f"{i['id']}: portrait_id is not a portrait of {i['teacher_id']}")
        if "package" in i and (i["portrait_id"] is None or package_version(i["portrait_id"], i["package"]) is None):
            out.append(f"{i['id']}: package is not one of this portrait's")
    return out


CROSS = {"manifest": cross_manifest, "answer": cross_answer, "outbox": cross_outbox, "error": lambda _: []}


def problems(kind, doc):
    errs = [f"{'/'.join(map(str, e.absolute_path)) or '(root)'}: {e.message[:160]}" for e in V[kind].iter_errors(doc)]
    return errs or CROSS[kind](doc)


# ---- refused payloads: each must fail -------------------------------------------------------------------------
M0, M1 = PACKAGE_SAMPLE["packages"]
A_DONE, A_REFUSED, A_CONFLICT = PACKAGE_SAMPLE["answers"]
O = OUTBOX_SAMPLE
ITEM = {i["kind"] + ("_" + i.get("field", "") if i["kind"] == "correct" else ""): i for i in O["items"]}


def edit(doc, fn):
    d = copy.deepcopy(doc)
    fn(d)
    return d


def drop(path):
    def fn(d):
        *head, last = path
        for k in head:
            d = d[k]
        del d[last]
    return fn


def put(path, value):
    def fn(d):
        *head, last = path
        for k in head:
            d = d[k]
        d[last] = value
    return fn


# a re-issue of packages[0] (say, a corrected record) with the same files: the next version, naming the one it supersedes
REISSUE = edit(M0, lambda d: d.update(package="charles-fillmore-1-v2", supersedes="charles-fillmore-1-v1", made="2027-01-04T02:10:00-05:00"))


def file_of(m, role):
    return next(i for i, f in enumerate(m["files"]) if f["role"] == role)


def page(*items):
    return {"contract": "nexus portraits outbox 1", "items": list(items), "next_cursor": items[-1]["cursor"] if items else "", "more": False}


REFUSED = {
    # the package
    "wrong contract string": ("manifest", edit(M0, put(["contract"], "nexus portraits package 2"))),
    "manifest with an unknown field": ("manifest", edit(M0, put(["email"], "a@b.c"))),
    "no white-500 file": ("manifest", edit(M0, lambda d: d["files"].pop(file_of(d, "white-500")))),
    "no original": ("manifest", edit(M0, lambda d: d["files"].pop(file_of(d, "original")))),
    "a file without its licence": ("manifest", edit(M0, drop(["files", 2, "licence"]))),
    "a file with an empty credit": ("manifest", edit(M0, put(["files", 2, "credit"], ""))),
    "a bad SHA-256": ("manifest", edit(M0, put(["files", 0, "sha256"], "abc"))),
    "bw-1000 at 500 px": ("manifest", edit(M0, put(["files", file_of(M0, "bw-1000"), "width"], 500))),
    "the mask as a JPEG": ("manifest", edit(M0, put(["files", file_of(M0, "mask"), "format"], "jpeg"))),
    "a file in a subfolder": ("manifest", edit(M0, put(["files", file_of(M0, "white-500"), "name"], "x/white-500.png"))),
    "a role named as another file": ("manifest", edit(M0, put(["files", file_of(M0, "white-500"), "name"], "bw-500.png"))),
    "source without a credit": ("manifest", edit(M0, drop(["source", "credit"]))),
    "an unknown match rule": ("manifest", edit(M0, put(["source", "matched_by"], "looks_like_him"))),
    "an unknown source": ("manifest", edit(M0, put(["source", "source"], "flickr"))),
    "replaces and replaces_waiting together": ("manifest", edit(M1, put(["portrait", "replaces"], "charles-fillmore-1"))),
    "a draft that failed its check": ("manifest", edit(M0, put(["portrait", "check", "result"], "failed"))),
    "package name of another portrait": ("manifest", edit(M0, put(["package"], "charles-fillmore-2-v1"))),
    "package name from a hash (the old form)": ("manifest", edit(M0, put(["package"], "charles-fillmore-1-f3811842e9ad"))),
    "package version v0": ("manifest", edit(M0, put(["package"], "charles-fillmore-1-v0"))),
    "portrait of another teacher": ("manifest", edit(M0, put(["portrait", "replaces_waiting"], "emma-curtis-hopkins-1"))),
    "supersedes another portrait's package": ("manifest", edit(REISSUE, put(["supersedes"], "charles-fillmore-2-v1"))),
    "a v1 that supersedes": ("manifest", edit(M0, put(["supersedes"], "charles-fillmore-1-v1"))),
    "a re-issue without supersedes": ("manifest", edit(REISSUE, put(["supersedes"], None))),
    "a re-issue that skips a version": ("manifest", edit(REISSUE, put(["package"], "charles-fillmore-1-v3"))),
    "approve naming another portrait's package": ("outbox", page(edit(ITEM["approve"], put(["package"], "charles-fillmore-2-v1")))),
    "an adaptation credit that drops the original's": ("manifest", edit(M0, put(["files", file_of(M0, "white-1000"), "credit"], "Portrait by New Thought Nexus"))),
    "a duplicated role": ("manifest", edit(M0, lambda d: d["files"].append(copy.deepcopy(d["files"][file_of(d, "mask")])))),
    "enhanced.png with enhance_route none": ("manifest", edit(M0, put(["portrait", "made_with", "enhance_route"], "none"))),
    # the answer
    "done without the new portrait": ("answer", edit(A_DONE, put(["result_portrait_id"], None))),
    "refused with free text": ("answer", edit(A_REFUSED, put(["refused_reason"], "it failed"))),
    "refused without a reason": ("answer", edit(A_REFUSED, put(["refused_reason"], None))),
    "conflict with a reason": ("answer", edit(A_CONFLICT, put(["refused_reason"], "draft_failed"))),
    "a decision answered done": ("answer", edit(A_DONE, put(["item_kind"], "approve"))),
    "an item id with a slash": ("answer", edit(A_DONE, put(["item_id"], "../x"))),
    # the outbox
    "wrong outbox contract": ("outbox", edit(O, put(["contract"], "nexus portraits outbox 2"))),
    "page without more": ("outbox", edit(O, drop(["more"]))),
    "turn_down without reason": ("outbox", page(edit(ITEM["turn_down"], drop(["reason"])))),
    "approve without the package": ("outbox", page(edit(ITEM["approve"], drop(["package"])))),
    "approve with a reason": ("outbox", page(edit(ITEM["approve"], put(["reason"], "quality")))),
    "set_main with a package": ("outbox", page(edit(ITEM["set_main"], put(["package"], ITEM["approve"]["package"])))),
    "correct without value": ("outbox", page(edit(ITEM["correct_approx_date"], drop(["value"])))),
    "approx_date given as text": ("outbox", page(edit(ITEM["correct_approx_date"], put(["value"], "1920")))),
    "best_known given as a number": ("outbox", page(edit(ITEM["correct_best_known"], put(["value"], 1)))),
    "turn_down with a field": ("outbox", page(edit(ITEM["turn_down"], put(["field"], "best_known")))),
    "try_link without link": ("outbox", page(edit(ITEM["try_link"], drop(["link"])))),
    "try_again without a portrait": ("outbox", page(edit(ITEM["try_again"], put(["portrait_id"], None)))),
    "try_again with a link": ("outbox", page(edit(ITEM["try_again"], put(["link"], "https://www.loc.gov/item/1/")))),
    "an unknown kind": ("outbox", page(edit(ITEM["try_again"], put(["kind"], "delete")))),
    "an item with an email": ("outbox", page(edit(ITEM["try_again"], put(["email"], "a@b.c")))),
    "an item without its id": ("outbox", page(edit(ITEM["try_again"], drop(["id"])))),
    "a cursor with a space": ("outbox", page(edit(ITEM["try_again"], put(["cursor"], "0 1")))),
    "next_cursor not the last item's": ("outbox", edit(O, put(["next_cursor"], "000100"))),
    "the same id twice": ("outbox", page(ITEM["approve"], edit(ITEM["approve"], put(["cursor"], "000999")))),
    "items newest first": ("outbox", page(ITEM["set_main"], ITEM["approve"])),
    "a portrait of another teacher": ("outbox", page(edit(ITEM["try_again"], put(["teacher_id"], "phineas-quimby")))),
    "a date without a zone": ("manifest", edit(M0, put(["made"], "2026-12-21T03:41:02"))),
    "a link that isn't a web address": ("outbox", page(edit(ITEM["try_link"], put(["link"], "File:Phineas Quimby.jpg")))),
    "an error of an unknown kind": ("error", {"kind": "conflict", "message": "x"}),
}

# ---- run -------------------------------------------------------------------------------------------------------
fails = 0
samples = [("manifest", f"packages[{i}]", m) for i, m in enumerate(PACKAGE_SAMPLE["packages"])]
samples += [("manifest", "re-issue v2 of packages[0]", REISSUE)]
samples += [("answer", f"answers[{i}]", a) for i, a in enumerate(PACKAGE_SAMPLE["answers"])]
samples += [("outbox", "outbox sample", O), ("outbox", "empty page", page()),
            ("error", "error", {"kind": "cursor_too_old", "message": "That cursor is older than 90 days; ask again without after."})]
for kind, name, doc in samples:
    found = problems(kind, doc)
    if found:
        fails += 1
        print("FAIL", name, found[:3])
if {i["kind"] for i in O["items"]} != set(OUTBOX_SCHEMA["$defs"]["item"]["properties"]["kind"]["enum"]):
    fails += 1
    print("FAIL outbox sample: not every kind is shown")
for name, (kind, doc) in REFUSED.items():
    if not problems(kind, doc):
        fails += 1
        print("SHOULD FAIL", name)
print(f"samples {len(samples)}, refused {len(REFUSED)}, fails {fails}")
sys.exit(1 if fails else 0)
