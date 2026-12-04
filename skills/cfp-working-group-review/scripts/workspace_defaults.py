#!/usr/bin/env python3
"""Built-in Drive folder and Teams destinations for the CFP workflow."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

from cfp_data import WG_SPECS


ROOT_FOLDER_ID = "1HAfbAmvKTD2mxyOKo9HBbOIGKApUmeFy"
INPUT_PARENT_ID = "1nlV_QnSr_l4_ao2G0Q3WbBK8XKcFRqOT"
OUTPUT_PARENT_ID = "1Ax9V_clwFUkIvRxnnRZlVfAu5o0ZGxBe"

MILA_CHAT_ID = "19:a7d25a4c-30ac-4a2d-b8db-10c7fafea7ca_abcc9400-2384-4b04-94f3-a369ec790684@unq.gbl.spaces"
ZACH_SELF_CHAT_ID = "48:notes"

FOLDER_IDS: dict[str, dict[str, str]] = {
    "wg1": {"input": "1i2lLFHejo0S-xiEU5xXIMlSgIpzI9AOK", "output": "1_m2EYMNKaX8aoZHkpzI30LCsGwZhOfFC"},
    "wg2": {"input": "1f9x4dtHgz2PaZB7dbriFLRUOWAxz9ZRP", "output": "1QT0Ps7r0v-RwP0y8upudRGOdKH5OJSbn"},
    "wg3": {"input": "11iREEDe-MgbWTbtybPRegHWyqR2zpsuy", "output": "1xRTv3YMf3wrUX7zSq52NRCGAag6k1bpH"},
    "wg4": {"input": "1a6zsTrMkXq09NlWzbj6F55Vma7e470JN", "output": "1G6YruP-E3tq7pDieCt1svNcY4EwAzrZB"},
    "wg5": {"input": "149sg5UTX3hnTMX4Y-KhdKuFslYIK6Bxl", "output": "1mTBslHOsBOPN20Acw2N6NgkZ613n0b4R"},
}

WORKSPACE_DEFAULTS: dict[str, Any] = {
    "schema_version": 1,
    "workspace": {
        "root_folder_id": ROOT_FOLDER_ID,
        "input_parent_id": INPUT_PARENT_ID,
        "output_parent_id": OUTPUT_PARENT_ID,
    },
    "review": {
        "base_url": "http://review.localhost:8765",
        "host": "127.0.0.1",
        "port": 8765,
    },
    "teams": {
        "review_chat_id": MILA_CHAT_ID,
        "review_recipient": "Mila",
        "operator_chat_id": ZACH_SELF_CHAT_ID,
        "operator_recipient": "Zach",
    },
    "sync": {
        "enabled": False,
        "remote": "",
        "branch": "main",
        "checkout": "~/.cfp-working-group-review/shared",
        "reviewer": "",
        "watcher": True,
    },
    "working_groups": {
        key: {
            "code": meta["code"],
            "name": meta["name"],
            "folder_name": f"{meta['code']}. {meta['name']}",
            "input_folder_id": FOLDER_IDS[key]["input"],
            "output_folder_id": FOLDER_IDS[key]["output"],
        }
        for key, meta in WG_SPECS.items()
    },
}


def default_config() -> dict[str, Any]:
    return deepcopy(WORKSPACE_DEFAULTS)


def merge_config(defaults: dict[str, Any], overrides: dict[str, Any]) -> dict[str, Any]:
    """Merge local overrides while treating blank strings as unset defaults."""

    merged = deepcopy(defaults)
    for key, value in overrides.items():
        if value is None or (isinstance(value, str) and not value.strip()):
            continue
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = merge_config(merged[key], value)
        else:
            merged[key] = deepcopy(value)
    return merged


def load_effective_config(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return default_config()
    try:
        overrides = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in {path}: {exc}") from exc
    if not isinstance(overrides, dict):
        raise ValueError(f"{path} must contain a JSON object.")
    return merge_config(WORKSPACE_DEFAULTS, overrides)
