#!/usr/bin/env python3
"""Build a hosted skill bundle from a skill folder.

Harness "Add From Link" reads a JSON bundle of the form
{"version": 1, "skillId": ..., "files": [{"path", "content", "mode"?}]}.
This script keeps bundle/<skill>.bundle.json in sync with skills/<skill>/.

Usage:
    python3 tools/build_bundle.py            # senate-chair
    python3 tools/build_bundle.py <skill>    # any skill folder
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SKIP_NAMES = {".DS_Store"}
SKIP_DIRS = {"__pycache__"}


def build(skill: str) -> Path:
    source = REPO_ROOT / "skills" / skill
    if not (source / "SKILL.md").is_file():
        raise SystemExit(f"not a skill folder (no SKILL.md): {source}")

    files = []
    for path in sorted(source.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(source).as_posix()
        if path.name in SKIP_NAMES or path.name.endswith(".pyc"):
            continue
        if SKIP_DIRS.intersection(path.relative_to(source).parts):
            continue
        entry = {"path": rel, "content": path.read_text(encoding="utf-8")}
        # Link installs cannot carry file modes, but the loader honors an
        # explicit mode where the host supports chmod. Only the entrypoint
        # wrapper needs it; scripts run through the interpreter.
        if rel.startswith("bin/") and path.stat().st_mode & 0o111:
            entry["mode"] = 0o755
        files.append(entry)

    bundle = {"version": 1, "skillId": skill, "files": files}
    target = REPO_ROOT / "bundle" / f"{skill}.bundle.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as handle:
        json.dump(bundle, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    return target


if __name__ == "__main__":
    name = sys.argv[1] if len(sys.argv) > 1 else "senate-chair"
    written = build(name)
    print(f"{name}: wrote {written.relative_to(REPO_ROOT)}")
