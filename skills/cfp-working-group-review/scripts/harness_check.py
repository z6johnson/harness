#!/usr/bin/env python3
"""Check the portable CFP review skill against the live Harness environment."""

from __future__ import annotations

import json
import os
import platform
import socket
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from cfp_data import WG_SPECS
from model_contract import MODEL_TYPE_VARIABLES
from workspace_defaults import load_effective_config


def item(level: str, key: str, message: str, fix: str = "") -> dict[str, str]:
    return {"level": level, "key": key, "message": message, "fix": fix}


def integration_state_path() -> Path | None:
    candidates: list[Path] = []
    triton_home = os.environ.get("TRITONAI_HOME")
    if triton_home:
        candidates.append(Path(triton_home) / "userdata" / "integrations" / "state.json")
    home = Path.home()
    candidates.extend(
        [
            home / ".tritonai-harness-nightly" / "userdata" / "integrations" / "state.json",
            home / ".tritonai-harness" / "userdata" / "integrations" / "state.json",
        ]
    )
    existing = [path for path in candidates if path.is_file()]
    if not existing:
        return None
    return max(existing, key=lambda path: path.stat().st_mtime)


def load_integration_state() -> tuple[Path | None, dict[str, Any]]:
    path = integration_state_path()
    if not path:
        return None, {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return path, {}
    return path, data if isinstance(data, dict) else {}


def enabled_capabilities(state: dict[str, Any], package: str) -> set[str]:
    installed = state.get("installed", {})
    package_state = installed.get(package, {}) if isinstance(installed, dict) else {}
    values = package_state.get("enabledCapabilities", []) if isinstance(package_state, dict) else []
    return {str(value) for value in values if isinstance(value, str)}


def _valid_id(value: Any) -> bool:
    text = str(value or "").strip()
    return len(text) >= 10 and not any(char.isspace() for char in text) and "<" not in text


def validate_config(config: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(config, dict):
        return ["Config root must be a JSON object."]

    review = config.get("review")
    base_url = ""
    if not isinstance(review, dict):
        errors.append("review must be an object.")
    else:
        base_url = str(review.get("base_url", "")).strip().rstrip("/")
        if not base_url:
            errors.append("review.base_url is required.")
        else:
            parsed = urlsplit(base_url)
            if parsed.scheme not in {"http", "https"} or not parsed.hostname:
                errors.append("review.base_url must be an absolute http(s) URL.")
            elif parsed.hostname in {"localhost", "127.0.0.1", "::1"}:
                errors.append(
                    "review.base_url must use a dotted host such as review.localhost; "
                    "bare localhost or an IP is not reliably clickable in Teams."
                )
            if parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
                errors.append("review.base_url must be the server origin without a path, query, or fragment.")
        port = review.get("port")
        if isinstance(port, bool) or not isinstance(port, int) or not 1024 <= port <= 65535:
            errors.append("review.port must be an integer from 1024 to 65535.")
        host = str(review.get("host", "")).strip()
        if not host:
            errors.append("review.host is required (127.0.0.1 for this computer or 0.0.0.0 for LAN access).")
        if base_url and isinstance(port, int) and not isinstance(port, bool):
            parsed = urlsplit(base_url)
            default_port = 443 if parsed.scheme == "https" else 80
            if (parsed.port or default_port) != port:
                errors.append("review.base_url port must match review.port.")

    teams = config.get("teams")
    if not isinstance(teams, dict):
        errors.append("teams must be an object.")
    elif not str(teams.get("review_chat_id", "")).strip():
        errors.append("teams.review_chat_id is required for review and package messages.")

    working_groups = config.get("working_groups")
    if not isinstance(working_groups, dict):
        return errors + ["working_groups must be an object."]
    input_ids: set[str] = set()
    output_ids: set[str] = set()
    for key, meta in WG_SPECS.items():
        wg = working_groups.get(key)
        if not isinstance(wg, dict):
            errors.append(f"working_groups.{key} is required.")
            continue
        if str(wg.get("code", "")) != meta["code"]:
            errors.append(f"working_groups.{key}.code must be {meta['code']}.")
        if str(wg.get("name", "")).strip() != meta["name"]:
            errors.append(f"working_groups.{key}.name must be {meta['name']}.")
        for field in ("input_folder_id", "output_folder_id"):
            value = str(wg.get(field, "")).strip()
            if not value:
                errors.append(f"working_groups.{key}.{field} is required.")
            elif not _valid_id(value):
                errors.append(f"working_groups.{key}.{field} does not look like a Google Drive folder ID.")
        input_id = str(wg.get("input_folder_id", "")).strip()
        output_id = str(wg.get("output_folder_id", "")).strip()
        if input_id:
            if input_id in input_ids:
                errors.append(f"Working groups must use separate input folders; {key} repeats another input folder.")
            input_ids.add(input_id)
        if output_id:
            if output_id in output_ids:
                errors.append(f"Working groups must use separate output folders; {key} repeats another output folder.")
            output_ids.add(output_id)
    overlap = input_ids & output_ids
    if overlap:
        errors.append("Input and output folders must be different: " + ", ".join(sorted(overlap)))
    return errors


def _port_in_use(host: str, port: int) -> bool:
    probe_host = "127.0.0.1" if host in {"0.0.0.0", "::"} else host
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(0.35)
    try:
        return sock.connect_ex((probe_host, port)) == 0
    except OSError:
        return False
    finally:
        sock.close()


def run_checks(config_path: Path, state_root: Path, skill_root: Path) -> dict[str, Any]:
    checks: list[dict[str, str]] = []
    major, minor = sys.version_info[:2]
    if (major, minor) >= (3, 9):
        checks.append(item("pass", "python", f"Python {platform.python_version()} is supported."))
    else:
        checks.append(item("fail", "python", "Python 3.9 or newer is required.", "Install Python 3.9+."))

    config: Any = {}
    config_loaded = False
    try:
        config = load_effective_config(config_path)
    except ValueError as exc:
        checks.append(item("fail", "config", str(exc), "Correct or remove the optional config.json override."))
    else:
        config_loaded = True
        if config_path.is_file():
            checks.append(item("pass", "config", f"Config overrides found: {config_path}"))
        else:
            checks.append(
                item(
                    "pass",
                    "config",
                    "Built-in Drive folder and Teams destination defaults are active; config.json is optional.",
                )
            )

    if config_loaded:
        for error in validate_config(config):
            checks.append(item("fail", "config", error, "Correct the optional config.json override."))

    try:
        state_root.mkdir(parents=True, exist_ok=True)
        probe = state_root / ".write-probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        checks.append(item("pass", "state", f"State root is writable: {state_root}"))
    except OSError as exc:
        checks.append(item("fail", "state", f"State root is not writable: {exc}", "Choose a writable CFP_REVIEW_HOME."))

    for relative in (
        "assets/review.css",
        "scripts/cfp_review.py",
        "scripts/cfp_data.py",
        "scripts/cfp_watch.py",
        "scripts/model_contract.py",
        "scripts/review_web.py",
        "scripts/workspace_defaults.py",
    ):
        path = skill_root / relative
        if path.is_file():
            checks.append(item("pass", "assets", f"Bundled file present: {relative}"))
        else:
            checks.append(item("fail", "assets", f"Missing bundled file: {relative}", "Reinstall the complete skill folder or ZIP."))

    checks.append(
        item(
            "pass",
            "model_types",
            "Model type variables are installed: "
            + ", ".join(f"{role}={model_type}" for role, model_type in MODEL_TYPE_VARIABLES.items())
            + ". Resolve them against the live catalog before scoring.",
        )
    )
    checks.append(
        item(
            "pass",
            "watcher",
            "Resident watcher bookkeeping is installed. The watcher requires a dedicated Harness thread with Google and Teams access plus a recurring scheduled task.",
        )
    )

    integration_path, integration_state = load_integration_state()
    if not integration_path:
        checks.append(
            item(
                "fail",
                "integrations",
                "Harness integration state was not found.",
                "Connect Google Workspace and Microsoft 365 in Settings > Plugins, then restart the check.",
            )
        )
    else:
        checks.append(item("pass", "integrations", f"Harness integration state found: {integration_path}"))

    google = enabled_capabilities(integration_state, "google-workspace")
    for capability in ("drive.read", "drive.write"):
        if capability in google:
            checks.append(item("pass", "google", f"Google Workspace capability enabled: {capability}"))
        else:
            checks.append(
                item(
                    "fail",
                    "google",
                    f"Google Workspace capability missing: {capability}",
                    "Enable Google Workspace > Drive read and write in Settings > Plugins.",
                )
            )

    microsoft = enabled_capabilities(integration_state, "microsoft-365")
    for capability in ("chat.read", "chat.write"):
        if capability in microsoft:
            checks.append(item("pass", "microsoft", f"Microsoft 365 capability enabled: {capability}"))
        else:
            checks.append(
                item(
                    "fail",
                    "microsoft",
                    f"Microsoft 365 capability missing: {capability}",
                    "Enable Microsoft 365 > Teams chat read and write in Settings > Plugins.",
                )
            )

    if google and "drive.organize" not in google:
        checks.append(
            item(
                "warn",
                "google_cleanup",
                "Drive organize/trash is disabled, so duplicate or erroneous Docs cannot be removed from this skill.",
                "Optional: enable Move and trash Drive items if automated cleanup is required. Rehearse release on a test folder.",
            )
        )

    review = config.get("review", {}) if isinstance(config, dict) else {}
    if isinstance(review, dict):
        base_url = str(review.get("base_url", "")).rstrip("/")
        host = str(review.get("host", "")).strip()
        port = review.get("port")
        if base_url.startswith("https://"):
            checks.append(
                item(
                    "warn",
                    "review_tls",
                    "The bundled server speaks HTTP only; the configured review URL uses HTTPS.",
                    "Put the server behind a TLS reverse proxy or change review.base_url to an http:// dotted host.",
                )
            )
        if isinstance(port, int) and not isinstance(port, bool) and host and _port_in_use(host, port):
            checks.append(
                item(
                    "warn",
                    "review_port",
                    f"Port {port} is already accepting connections.",
                    "This is expected if the review server is already running; otherwise change review.port.",
                )
            )

    package_chat = ""
    if isinstance(config, dict) and isinstance(config.get("teams"), dict):
        package_chat = str(config["teams"].get("review_chat_id", "")).strip()
    if package_chat and any(token in package_chat.lower() for token in ("mila", "name", "chat id")):
        checks.append(
            item(
                "warn",
                "teams_destination",
                "The Teams destination looks like a label rather than a provider chat ID.",
                "Use the exact id returned by microsoft365.chat.list after verifying the destination name.",
            )
        )

    checks.append(
        item(
            "pass",
            "n8n",
            "No n8n workflow, credential, or endpoint is required by this skill.",
        )
    )
    checks.append(
        item(
            "warn",
            "write_approvals",
            "Business approval is one per external stage and covers the full manifest. Harness connectors may still ask once per Google Doc or Teams send; the skill cannot disable those platform prompts.",
            "Approve the single manifest once, then approve the remaining connector prompts as they appear. A truly single platform prompt requires a separately authorized batch runner.",
        )
    )

    failures = sum(1 for check in checks if check["level"] == "fail")
    warnings = sum(1 for check in checks if check["level"] == "warn")
    return {
        "ok": failures == 0,
        "failures": failures,
        "warnings": warnings,
        "checks": checks,
        "config_path": str(config_path),
        "state_root": str(state_root),
    }


def print_report(report: dict[str, Any]) -> None:
    for check in report["checks"]:
        label = check["level"].upper()
        print(f"[{label}] {check['message']}")
        if check["level"] != "pass" and check["fix"]:
            print(f"       Fix: {check['fix']}")
    print(
        f"\nResult: {report['failures']} blocker(s), {report['warnings']} warning(s). "
        f"State: {report['state_root']}"
    )
