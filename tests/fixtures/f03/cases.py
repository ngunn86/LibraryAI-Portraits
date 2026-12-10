"""F-03 test helpers: the contracts' samples and refused payloads, and package folders.

Read-only for later cards (F-05, F-53, F-58 may import this file by path). Not product code.

- `load_check_contracts()` runs `brain/contracts/check_contracts.py` up to its "# ---- run"
  section and returns its namespace (`problems`, `REFUSED`, `PACKAGE_SAMPLE`,
  `OUTBOX_SAMPLE`, `REISSUE`, `page`, ...), so the payloads come from that file itself.
- `contract_samples(ns)` lists the same samples, in the same order, as its run section.
- `reported_counts()` runs the file and reads its summary line: (samples, refused, fails).
- `build_package_folder(root, manifest, ...)` writes a package folder whose files' bytes,
  sizes and SHA-256s match the manifest (its `sha256` and `bytes` are rewritten to fit).
"""

from __future__ import annotations

import copy
import functools
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
CONTRACTS = REPO / "brain" / "contracts"
CHECK_CONTRACTS = CONTRACTS / "check_contracts.py"
CONTRACT_FILES = (
    "portraits-package.schema.json",
    "portraits-package.sample.json",
    "portraits-outbox.schema.json",
    "portraits-outbox.sample.json",
)


@functools.cache
def load_check_contracts() -> dict:
    source = CHECK_CONTRACTS.read_text(encoding="utf-8")
    marker = "# ---- run"
    assert marker in source, "check_contracts.py no longer has its run section"
    ns: dict = {"__file__": str(CHECK_CONTRACTS), "__name__": "check_contracts_f03"}
    exec(compile(source[: source.index(marker)], str(CHECK_CONTRACTS), "exec"), ns)
    return ns


def contract_samples(ns: dict) -> list[tuple[str, str, dict]]:
    """The samples check_contracts.py checks, built the same way as its run section."""
    package_sample, outbox = ns["PACKAGE_SAMPLE"], ns["OUTBOX_SAMPLE"]
    out = [("manifest", f"packages[{i}]", m) for i, m in enumerate(package_sample["packages"])]
    out += [("manifest", "re-issue v2 of packages[0]", ns["REISSUE"])]
    out += [("answer", f"answers[{i}]", a) for i, a in enumerate(package_sample["answers"])]
    out += [("outbox", "outbox sample", outbox), ("outbox", "empty page", ns["page"]())]
    out += [
        (
            "error",
            "error",
            {
                "kind": "cursor_too_old",
                "message": "That cursor is older than 90 days; ask again without after.",
            },
        )
    ]
    return out


@functools.cache
def reported_counts() -> tuple[int, int, int]:
    """Run check_contracts.py (offline) and read 'samples N, refused M, fails F'."""
    done = subprocess.run(
        [sys.executable, str(CHECK_CONTRACTS)], capture_output=True, text=True, timeout=120
    )
    found = re.search(r"samples (\d+), refused (\d+), fails (\d+)", done.stdout)
    assert found, f"check_contracts.py printed no summary: {done.stdout!r} {done.stderr!r}"
    return int(found[1]), int(found[2]), int(found[3])


def file_bytes(name: str, index: int) -> bytes:
    """Small, distinct content for one listed file."""
    return (f"F-03 test content for {name}\n").encode() * (index + 2)


def build_package_folder(
    root: Path,
    manifest: dict,
    *,
    teacher_dir: str | None = None,
    folder_name: str | None = None,
) -> tuple[Path, dict]:
    """Write <root>/<teacher_dir>/<folder_name>/: every listed file, then manifest.json.

    Defaults: the manifest's own teacher id and package name. Returns (folder, manifest).
    """
    m = copy.deepcopy(manifest)
    folder = root / (teacher_dir or m["teacher"]["teacher_id"]) / (folder_name or m["package"])
    folder.mkdir(parents=True)
    for i, entry in enumerate(m["files"]):
        data = file_bytes(entry["name"], i)
        (folder / entry["name"]).write_bytes(data)
        entry["bytes"] = len(data)
        entry["sha256"] = hashlib.sha256(data).hexdigest()
    write_manifest(folder, m)
    return folder, m


def write_manifest(folder: Path, manifest: dict) -> None:
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def tree(folder: Path) -> dict[str, bytes]:
    """Every file under folder, by relative path, with its bytes (to show nothing changed)."""
    return {
        str(p.relative_to(folder)): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()
    }
