"""F-19 acceptance, part 4: no model D-79 turned down for its licence is named (PIP-25, D-79).

Covers the check: no file, setting or dependency names CodeFormer, RMBG-2.0, 4x-UltraSharp or
FLUX.1 Kontext.

Where it looks: every text file under `src/` (the code, the committed settings in `config.py`,
the prompts, the ComfyUI workflow), `pyproject.toml` and `requirements.lock`; and the committed
settings as F-51 loads them. The notes in `brain/` and the tests themselves are not scanned (they
name the models to rule them out). Matching ignores case, spaces, `-`, `_` and `.`.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TEXT_SUFFIXES = {".py", ".json", ".md", ".sql", ".toml", ".txt", ".yaml", ".yml", ".cfg", ".ini"}
FORBIDDEN = ("codeformer", "rmbg", "ultrasharp", "flux1", "kontext")


def _squash(text: str) -> str:
    return re.sub(r"[\s\-_.]", "", text.lower())


def _hits(text: str) -> list[str]:
    flat = _squash(text)
    return [name for name in FORBIDDEN if name in flat]


def test_f19_no_file_setting_or_dependency_names_codeformer_rmbg_ultrasharp_or_flux_kontext(
    monkeypatch, tmp_path
):
    files = [p for p in (REPO / "src").rglob("*") if p.is_file() and p.suffix in TEXT_SUFFIXES]
    files += [REPO / "pyproject.toml", REPO / "requirements.lock"]
    found = {}
    for path in files:
        if not path.exists():
            continue
        hits = _hits(path.read_text(encoding="utf-8", errors="replace"))
        if hits:
            found[str(path.relative_to(REPO))] = hits
    assert found == {}, found
    # the workflow is among the files scanned
    assert (REPO / "src/portraits/restore/workflows/qwen_image_edit_2511.json").is_file()

    monkeypatch.setenv("PORTRAITS_LOCAL_SETTINGS", str(tmp_path / "no-local-settings.toml"))
    monkeypatch.setenv("PORTRAITS_ENV_FILE", str(tmp_path / "no-env-file"))
    from portraits.config import load_settings

    s = load_settings()
    names = ("models", "restore")
    loaded = json.dumps({n: s.value(n) for n in names}, default=str)
    assert _hits(loaded) == []
