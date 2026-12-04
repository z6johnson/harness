#!/usr/bin/env python3
"""Shared review-state sync over a private git repository."""

from __future__ import annotations

import re
import shutil
import subprocess
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from cfp_data import WG_SPECS, load_json, object_hash, sha256_bytes, utc_now, write_json_atomic
from workspace_defaults import load_effective_config


DEFAULT_BRANCH = "main"
DEFAULT_CHECKOUT = "~/.cfp-working-group-review/shared"
CONFLICT_WINDOW_SECONDS = 600

_LOCK = threading.Lock()
_LAST_ERROR = ""
_LAST_SYNC = ""


class SyncError(RuntimeError):
    pass


def config_path(home: Path) -> Path:
    return home / "config.json"


def sync_settings(home: Path) -> dict[str, Any]:
    config = load_effective_config(config_path(home))
    raw = config.get("sync", {}) if isinstance(config.get("sync"), dict) else {}
    return {
        "enabled": bool(raw.get("enabled")),
        "remote": str(raw.get("remote", "")).strip(),
        "branch": str(raw.get("branch", DEFAULT_BRANCH)).strip() or DEFAULT_BRANCH,
        "checkout": str(raw.get("checkout", DEFAULT_CHECKOUT)).strip() or DEFAULT_CHECKOUT,
        "reviewer": str(raw.get("reviewer", "")).strip(),
        "watcher": bool(raw.get("watcher", True)),
    }


def enabled(home: Path) -> bool:
    settings = sync_settings(home)
    return bool(settings["enabled"] and settings["remote"])


def checkout_path(home: Path) -> Path:
    return Path(sync_settings(home)["checkout"]).expanduser()


def wg_dir(home: Path, wg: str) -> Path:
    return home / "state" / wg


def _state_path(home: Path) -> Path:
    return home / "sync.json"


def _save_run_state(home: Path, ok: bool, error: str = "") -> None:
    try:
        write_json_atomic(
            _state_path(home),
            {"ok": ok, "synced_at": utc_now(), "error": error[:400]},
        )
    except OSError:
        pass


def _git(checkout: Path, *args: str, check: bool = True, timeout: int = 90) -> subprocess.CompletedProcess:
    result = subprocess.run(
        ["git", "-C", str(checkout), *args],
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if check and result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()
        raise SyncError(f"git {' '.join(args)} failed: {detail[:400]}")
    return result


def _run(args: list[str], timeout: int = 120) -> subprocess.CompletedProcess:
    result = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()
        raise SyncError(f"{' '.join(args[:2])} failed: {detail[:400]}")
    return result


def ensure_checkout(home: Path) -> Path:
    settings = sync_settings(home)
    if not settings["remote"]:
        raise SyncError("Shared sync is not configured. Set sync.remote in the private config.")
    path = Path(settings["checkout"]).expanduser()
    if not path.is_dir():
        path.parent.mkdir(parents=True, exist_ok=True)
        _run(["git", "clone", "--branch", settings["branch"], settings["remote"], str(path)])
    if not (path / ".git").is_dir():
        raise SyncError(f"Shared sync checkout is not a git repository: {path}")
    remote = _git(path, "remote", "get-url", "origin", check=False)
    current = (remote.stdout or "").strip()
    if current and current != settings["remote"]:
        raise SyncError("The shared sync checkout points at a different remote. Reconfigure it explicitly.")
    name = _git(path, "config", "user.name", check=False).stdout.strip()
    if name != "CFP Review Sync":
        _git(path, "config", "user.name", "CFP Review Sync")
    email = _git(path, "config", "user.email", check=False).stdout.strip()
    if email != "cfp-review@localhost":
        _git(path, "config", "user.email", "cfp-review@localhost")
    (path / "state").mkdir(exist_ok=True)
    return path


def configure(
    home: Path,
    remote: str,
    reviewer: str = "",
    branch: str = DEFAULT_BRANCH,
    checkout: str = DEFAULT_CHECKOUT,
    watcher: bool = True,
) -> dict[str, Any]:
    config = load_effective_config(config_path(home))
    config = dict(config)
    config["sync"] = {
        "enabled": True,
        "remote": remote.strip(),
        "branch": (branch or DEFAULT_BRANCH).strip(),
        "checkout": (checkout or DEFAULT_CHECKOUT).strip(),
        "reviewer": reviewer.strip(),
        "watcher": bool(watcher),
    }
    write_json_atomic(config_path(home), config)
    path = ensure_checkout(home)
    return {"ok": True, "checkout": str(path), "remote": config["sync"]["remote"], "branch": config["sync"]["branch"]}


def _copy_file(source: Path, destination: Path) -> None:
    if not source.is_file():
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)


def _safe_id(value: str) -> str:
    text = str(value).strip()
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,100}", text):
        raise SyncError(f"Unsafe submission id for shared state: {text!r}")
    return text


def _batch_dir(checkout: Path, wg: str, fingerprint: str) -> Path:
    return checkout / "state" / wg / fingerprint


def _export_batch(home: Path, wg: str, checkout: Path, reviewer: str) -> str | None:
    local = wg_dir(home, wg)
    batch = load_json(local / "batch.json", {})
    if not isinstance(batch, dict) or not batch.get("batch_fingerprint"):
        return None
    fingerprint = str(batch["batch_fingerprint"])
    destination = _batch_dir(checkout, wg, fingerprint)
    destination.mkdir(parents=True, exist_ok=True)

    _copy_file(local / "batch.json", destination / "batch.json")
    _copy_file(local / "scores.json", destination / "scores.json")
    _copy_file(local / "review" / "manifest.json", destination / "review" / "manifest.json")
    for name in ("notice.json", "receipt.json"):
        _copy_file(local / "review" / name, destination / "review" / name)
    conflict_source = local / "sync_conflicts.json"
    conflict_target = destination / "sync_conflicts.json"
    if conflict_source.is_file():
        _copy_file(conflict_source, conflict_target)
    elif conflict_target.exists():
        conflict_target.unlink()
    for name in (
        "manifest.json",
        "generate_request.json",
        "approval.json",
        "receipt.json",
        "receipts.json",
        "watch.json",
        "operator_notice.json",
        "operator_receipt.json",
    ):
        _copy_file(local / "package" / name, destination / "package" / name)
    docs = local / "package" / "docs"
    if docs.is_dir():
        target_docs = destination / "package" / "docs"
        target_docs.mkdir(parents=True, exist_ok=True)
        for item in docs.glob("*.html"):
            shutil.copy2(item, target_docs / item.name)

    decisions_dir = destination / "decisions"
    decisions_dir.mkdir(parents=True, exist_ok=True)
    for stale in decisions_dir.glob("*.json"):
        stale.unlink()
    decisions = load_json(local / "decisions.json", {})
    if isinstance(decisions, dict):
        for submission_id, record in decisions.items():
            if isinstance(record, dict):
                write_json_atomic(decisions_dir / f"{_safe_id(str(submission_id))}.json", record)

    manifest = load_json(local / "review" / "manifest.json", {})
    review_manifest_hash = str(manifest.get("manifest_hash", "")) if isinstance(manifest, dict) else ""
    write_json_atomic(
        destination / "meta.json",
        {
            "schema_version": 1,
            "working_group": wg,
            "batch_fingerprint": fingerprint,
            "csv_sha256": batch.get("csv_sha256", ""),
            "review_token": batch.get("review_token", ""),
            "review_manifest_hash": review_manifest_hash,
            "submission_count": batch.get("submission_count", 0),
            "reviewer": reviewer,
            "exported_at": utc_now(),
        },
    )
    return fingerprint


def export_all(home: Path, checkout: Path) -> list[str]:
    reviewer = sync_settings(home)["reviewer"]
    exported: list[str] = []
    for wg in sorted(WG_SPECS):
        fingerprint = _export_batch(home, wg, checkout, reviewer)
        if fingerprint:
            exported.append(f"{wg}:{fingerprint}")
    return exported


def verify_manifest(manifest: Any) -> bool:
    if not isinstance(manifest, dict) or not manifest.get("manifest_hash"):
        return False
    core = {
        key: value
        for key, value in manifest.items()
        if key not in {"manifest_hash", "generated_at", "approval_prompt"}
    }
    return object_hash(core) == str(manifest["manifest_hash"])


def _timestamp(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _decision_time(record: dict[str, Any]) -> datetime | None:
    return _timestamp(record.get("reviewed_at")) or _timestamp(record.get("updated_at"))


def _conflicts_path(home: Path, wg: str) -> Path:
    return wg_dir(home, wg) / "sync_conflicts.json"


def read_conflicts(home: Path, wg: str) -> list[dict[str, Any]]:
    payload = load_json(_conflicts_path(home, wg), {})
    conflicts = payload.get("conflicts", []) if isinstance(payload, dict) else []
    return [item for item in conflicts if isinstance(item, dict)]


def _record_conflict(home: Path, wg: str, conflict: dict[str, Any]) -> None:
    existing = read_conflicts(home, wg)
    conflict = dict(conflict)
    key = (conflict.get("submission_id"), conflict.get("local_decision"), conflict.get("remote_decision"))
    for item in existing:
        if (item.get("submission_id"), item.get("local_decision"), item.get("remote_decision")) == key:
            return
    existing.append(conflict)
    write_json_atomic(
        _conflicts_path(home, wg),
        {"schema_version": 1, "working_group": wg, "conflicts": existing, "updated_at": utc_now()},
    )


def clear_resolved_conflict(wg_path: Path, submission_id: str, decision: str) -> None:
    path = wg_path / "sync_conflicts.json"
    payload = load_json(path, {})
    if not isinstance(payload, dict):
        return
    conflicts = payload.get("conflicts", [])
    if not isinstance(conflicts, list):
        return
    remaining = [
        item
        for item in conflicts
        if not (isinstance(item, dict) and str(item.get("submission_id")) == str(submission_id) and decision)
    ]
    if len(remaining) == len(conflicts):
        return
    if remaining:
        payload["conflicts"] = remaining
        payload["updated_at"] = utc_now()
        write_json_atomic(path, payload)
    else:
        path.unlink(missing_ok=True)


def _merge_decisions(home: Path, wg: str, local: dict[str, Any], remote: dict[str, Any]) -> bool:
    changed = False
    for submission_id, incoming in remote.items():
        if not isinstance(incoming, dict):
            continue
        current = local.get(submission_id)
        if not isinstance(current, dict):
            local[submission_id] = incoming
            changed = True
            continue
        if current.get("decision") == incoming.get("decision") and current.get("note") == incoming.get("note"):
            if (_decision_time(incoming) or datetime.min.replace(tzinfo=timezone.utc)) > (
                _decision_time(current) or datetime.min.replace(tzinfo=timezone.utc)
            ):
                local[submission_id] = incoming
                changed = True
            continue
        incoming_time = _decision_time(incoming)
        current_time = _decision_time(current)
        newer = incoming if (incoming_time or datetime.min.replace(tzinfo=timezone.utc)) > (
            current_time or datetime.min.replace(tzinfo=timezone.utc)
        ) else current
        local[submission_id] = newer
        changed = changed or newer is incoming
        if (
            current.get("decision")
            and incoming.get("decision")
            and current.get("decision") != incoming.get("decision")
            and incoming_time
            and current_time
            and abs((incoming_time - current_time).total_seconds()) <= CONFLICT_WINDOW_SECONDS
        ):
            _record_conflict(
                home,
                wg,
                {
                    "type": "decision",
                    "submission_id": submission_id,
                    "local_decision": current.get("decision", ""),
                    "remote_decision": incoming.get("decision", ""),
                    "local_reviewed_at": current.get("reviewed_at", ""),
                    "remote_reviewed_at": incoming.get("reviewed_at", ""),
                    "detected_at": utc_now(),
                },
            )
    return changed


def _merge_receipts(local: dict[str, Any], remote: dict[str, Any]) -> dict[str, Any]:
    merged = dict(local)
    local_docs = local.get("documents", {}) if isinstance(local.get("documents"), dict) else {}
    remote_docs = remote.get("documents", {}) if isinstance(remote.get("documents"), dict) else {}
    documents = dict(local_docs)
    for submission_id, record in remote_docs.items():
        if submission_id not in documents:
            documents[submission_id] = record
    merged.update({key: value for key, value in remote.items() if key != "documents"})
    merged["documents"] = documents
    return merged


def _import_batch(home: Path, wg: str, source: Path) -> dict[str, Any]:
    remote_batch = load_json(source / "batch.json", {})
    if not isinstance(remote_batch, dict) or not remote_batch.get("batch_fingerprint"):
        return {"wg": wg, "status": "skipped"}
    fingerprint = str(remote_batch["batch_fingerprint"])
    local = wg_dir(home, wg)
    local_batch = load_json(local / "batch.json", {})
    local_fingerprint = str(local_batch.get("batch_fingerprint", "")) if isinstance(local_batch, dict) else ""

    if local_fingerprint and local_fingerprint != fingerprint:
        _record_conflict(
            home,
            wg,
            {
                "type": "batch",
                "local_fingerprint": local_fingerprint,
                "remote_fingerprint": fingerprint,
                "detected_at": utc_now(),
            },
        )
        return {"wg": wg, "status": "batch_conflict"}

    manifest = load_json(source / "review" / "manifest.json", {})
    if manifest and not verify_manifest(manifest):
        raise SyncError(f"Shared review manifest for {wg} failed hash verification.")

    if not local_fingerprint:
        local.mkdir(parents=True, exist_ok=True)
        _copy_file(source / "batch.json", local / "batch.json")
        _copy_file(source / "scores.json", local / "scores.json")
        _copy_file(source / "review" / "manifest.json", local / "review" / "manifest.json")

    for name in ("notice.json", "receipt.json"):
        source_file = source / "review" / name
        if source_file.is_file() and not (local / "review" / name).exists():
            _copy_file(source_file, local / "review" / name)

    decisions = load_json(local / "decisions.json", {})
    decisions = decisions if isinstance(decisions, dict) else {}
    remote_decisions: dict[str, Any] = {}
    for path in sorted((source / "decisions").glob("*.json")):
        record = load_json(path, None)
        if isinstance(record, dict):
            remote_decisions[path.stem] = record
    changed = _merge_decisions(home, wg, decisions, remote_decisions)
    if changed:
        write_json_atomic(local / "decisions.json", decisions)
    remote_conflicts = load_json(source / "sync_conflicts.json", {})
    if isinstance(remote_conflicts, dict):
        for conflict in remote_conflicts.get("conflicts", []):
            if isinstance(conflict, dict):
                _record_conflict(home, wg, conflict)

    local_package = local / "package"
    remote_package = source / "package"
    remote_manifest = load_json(remote_package / "manifest.json", {})
    if isinstance(remote_manifest, dict) and remote_manifest.get("manifest_hash"):
        local_manifest = load_json(local_package / "manifest.json", {})
        local_hash = str(local_manifest.get("manifest_hash", "")) if isinstance(local_manifest, dict) else ""
        if local_hash and local_hash != remote_manifest.get("manifest_hash"):
            _record_conflict(
                home,
                wg,
                {"type": "package", "local_hash": local_hash, "remote_hash": remote_manifest.get("manifest_hash"), "detected_at": utc_now()},
            )
        else:
            _copy_file(remote_package / "manifest.json", local_package / "manifest.json")

    remote_approval = load_json(remote_package / "approval.json", {})
    if isinstance(remote_approval, dict) and remote_approval.get("manifest_hash"):
        local_approval = load_json(local_package / "approval.json", {})
        local_hash = str(local_approval.get("manifest_hash", "")) if isinstance(local_approval, dict) else ""
        if local_hash and local_hash != remote_approval.get("manifest_hash"):
            _record_conflict(
                home,
                wg,
                {"type": "approval", "local_hash": local_hash, "remote_hash": remote_approval.get("manifest_hash"), "detected_at": utc_now()},
            )
        else:
            _copy_file(remote_package / "approval.json", local_package / "approval.json")

    for name in ("generate_request.json", "receipt.json"):
        if not (local_package / name).exists():
            _copy_file(remote_package / name, local_package / name)

    remote_notice = load_json(remote_package / "operator_notice.json", {})
    if isinstance(remote_notice, dict) and remote_notice.get("manifest_hash"):
        local_notice = load_json(local_package / "operator_notice.json", {})
        local_notice = local_notice if isinstance(local_notice, dict) else {}
        replace_notice = not local_notice.get("manifest_hash")
        if local_notice.get("manifest_hash") and local_notice.get("manifest_hash") != remote_notice.get("manifest_hash"):
            remote_time = _timestamp(remote_notice.get("created_at")) or datetime.min.replace(tzinfo=timezone.utc)
            local_time = _timestamp(local_notice.get("created_at")) or datetime.min.replace(tzinfo=timezone.utc)
            replace_notice = remote_time > local_time
        if replace_notice:
            _copy_file(remote_package / "operator_notice.json", local_package / "operator_notice.json")
            (local_package / "operator_receipt.json").unlink(missing_ok=True)
    if not (local_package / "operator_receipt.json").exists():
        _copy_file(remote_package / "operator_receipt.json", local_package / "operator_receipt.json")
    for name in ("receipts.json", "watch.json"):
        remote_payload = load_json(remote_package / name, None)
        if not isinstance(remote_payload, dict):
            continue
        local_payload = load_json(local_package / name, {})
        if name == "receipts.json" and isinstance(local_payload, dict):
            write_json_atomic(local_package / name, _merge_receipts(local_payload, remote_payload))
        elif not (local_package / name).exists():
            _copy_file(remote_package / name, local_package / name)
    docs = remote_package / "docs"
    if docs.is_dir():
        target_docs = local_package / "docs"
        target_docs.mkdir(parents=True, exist_ok=True)
        for item in docs.glob("*.html"):
            if not (target_docs / item.name).exists():
                shutil.copy2(item, target_docs / item.name)
    return {"wg": wg, "status": "merged", "batch_fingerprint": fingerprint}


def import_all(home: Path, checkout: Path) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    root = checkout / "state"
    if not root.is_dir():
        return results
    for batch_file in sorted(root.glob("*/*/batch.json")):
        wg = batch_file.parent.parent.name
        if wg not in WG_SPECS:
            continue
        results.append(_import_batch(home, wg, batch_file.parent))
    return results


def _shared_batch(checkout: Path, wg: str) -> dict[str, Any] | None:
    for batch_file in sorted((checkout / "state" / wg).glob("*/batch.json")):
        batch = load_json(batch_file, None)
        if isinstance(batch, dict) and batch.get("batch_fingerprint"):
            return batch
    return None


def batch_origin(home: Path, wg: str) -> str:
    """Return "shared" when the local batch matches the published shared batch."""

    if not enabled(home):
        return "local"
    local = load_json(wg_dir(home, wg) / "batch.json", {})
    local_fingerprint = str(local.get("batch_fingerprint", "")) if isinstance(local, dict) else ""
    if not local_fingerprint:
        return "local"
    checkout = checkout_path(home)
    if not checkout.is_dir():
        return "local"
    shared = _shared_batch(checkout, wg)
    if isinstance(shared, dict) and str(shared.get("batch_fingerprint", "")) == local_fingerprint:
        return "shared"
    return "local"


def adopt_batch(
    home: Path,
    wg: str,
    csv_path: Path | None = None,
    allow_replace: bool = False,
) -> dict[str, Any] | None:
    """Pull shared state and return the shared review manifest, if one exists.

    With no CSV path, a second device adopts the published batch without reading
    the original CSV. With a CSV path, the bytes must match the shared batch.

    With allow_replace, a finished local batch is archived automatically when the
    shared state publishes a different one, so switching to a shared batch needs
    no manual state surgery.
    """

    if not enabled(home):
        return None
    result = pull(home)
    if not result.get("ok"):
        raise SyncError(result.get("error", "Shared state is unavailable."))
    batch_conflicts = [item for item in read_conflicts(home, wg) if item.get("type") == "batch"]
    if batch_conflicts and allow_replace:
        # Local import keeps cfp_review -> cfp_sync one-directional at import time.
        from cfp_review import _archive_current

        _archive_current(home, wg)
        result = pull(home)
        if not result.get("ok"):
            raise SyncError(result.get("error", "Shared state is unavailable."))
    for conflict in read_conflicts(home, wg):
        if conflict.get("type") == "batch":
            raise SyncError(
                "This device and the shared state prepared different batches for the same working group. "
                "Resolve the batch conflict before building another review page."
            )
    shared_batch = _shared_batch(checkout_path(home), wg)
    if not shared_batch:
        return None
    batch = load_json(wg_dir(home, wg) / "batch.json", {})
    if not isinstance(batch, dict) or not batch.get("batch_fingerprint"):
        return None
    if str(batch.get("batch_fingerprint")) != str(shared_batch.get("batch_fingerprint")):
        return None
    if csv_path is not None:
        try:
            csv_sha = sha256_bytes(csv_path.read_bytes())
        except OSError as exc:
            raise SyncError(f"Could not read the CSV for shared batch matching: {exc}") from exc
        if str(batch.get("csv_sha256", "")) != csv_sha:
            return None
    manifest = load_json(wg_dir(home, wg) / "review" / "manifest.json", {})
    if not isinstance(manifest, dict) or not manifest.get("manifest_hash"):
        return None
    if not verify_manifest(manifest):
        raise SyncError(f"Shared review manifest for {wg} failed hash verification.")
    return manifest


def _checkout_dirty(checkout: Path) -> bool:
    result = _git(checkout, "status", "--porcelain", check=False)
    return bool((result.stdout or "").strip())


def pull(home: Path) -> dict[str, Any]:
    global _LAST_ERROR, _LAST_SYNC
    if not enabled(home):
        return {"ok": False, "reason": "disabled"}
    settings = sync_settings(home)
    with _LOCK:
        try:
            checkout = ensure_checkout(home)
            _git(checkout, "fetch", "origin", settings["branch"])
            rebase = _git(checkout, "rebase", f"origin/{settings['branch']}", check=False)
            if rebase.returncode != 0:
                _git(checkout, "rebase", "--abort", check=False)
                raise SyncError("Shared state has a git conflict. Resolve it in the state checkout before continuing.")
            results = import_all(home, checkout)
            _LAST_SYNC = utc_now()
            _LAST_ERROR = ""
            _save_run_state(home, True)
            return {"ok": True, "imported": results, "synced_at": _LAST_SYNC}
        except Exception as exc:  # keep serving locally when sync is unavailable
            _LAST_ERROR = str(exc)[:400]
            _save_run_state(home, False, _LAST_ERROR)
            return {"ok": False, "error": _LAST_ERROR}


def publish(home: Path, message: str = "Sync review state") -> dict[str, Any]:
    global _LAST_ERROR, _LAST_SYNC
    if not enabled(home):
        return {"ok": False, "reason": "disabled"}
    settings = sync_settings(home)
    with _LOCK:
        try:
            checkout = ensure_checkout(home)
            for attempt in range(3):
                _git(checkout, "fetch", "origin", settings["branch"])
                rebase = _git(checkout, "rebase", f"origin/{settings['branch']}", check=False)
                if rebase.returncode != 0:
                    _git(checkout, "rebase", "--abort", check=False)
                    raise SyncError("Shared state has a git conflict. Resolve it in the state checkout before publishing.")
                import_all(home, checkout)
                export_all(home, checkout)
                _git(checkout, "add", "-A")
                status = _git(checkout, "status", "--porcelain", check=False)
                if (status.stdout or "").strip():
                    reviewer = settings["reviewer"] or "reviewer"
                    _git(checkout, "commit", "-m", f"{message} ({reviewer})")
                push = _git(checkout, "push", "origin", settings["branch"], check=False, timeout=120)
                if push.returncode == 0:
                    _LAST_SYNC = utc_now()
                    _LAST_ERROR = ""
                    _save_run_state(home, True)
                    return {"ok": True, "attempts": attempt + 1, "synced_at": _LAST_SYNC}
            raise SyncError("Could not publish shared state after three attempts.")
        except Exception as exc:
            _LAST_ERROR = str(exc)[:400]
            _save_run_state(home, False, _LAST_ERROR)
            return {"ok": False, "error": _LAST_ERROR}


def status(home: Path) -> dict[str, Any]:
    settings = sync_settings(home)
    stored = load_json(_state_path(home), {})
    stored = stored if isinstance(stored, dict) else {}
    payload: dict[str, Any] = {
        "enabled": enabled(home),
        "remote": settings["remote"],
        "branch": settings["branch"],
        "checkout": settings["checkout"],
        "reviewer": settings["reviewer"],
        "watcher": settings["watcher"],
        "watcher_role": "package" if settings["watcher"] else "review-only",
        "last_sync": _LAST_SYNC or stored.get("synced_at", ""),
        "last_error": _LAST_ERROR or stored.get("error", ""),
        "conflicts": {wg: read_conflicts(home, wg) for wg in sorted(WG_SPECS) if read_conflicts(home, wg)},
    }
    if not enabled(home):
        return payload
    try:
        checkout = ensure_checkout(home)
        head = _git(checkout, "rev-parse", "--short", "HEAD", check=False).stdout.strip()
        payload["head"] = head
        payload["dirty"] = _checkout_dirty(checkout)
        counts = _git(checkout, "rev-list", "--left-right", "--count", f"origin/{settings['branch']}...HEAD", check=False)
        parts = (counts.stdout or "").split()
        if len(parts) == 2:
            payload["behind"], payload["ahead"] = int(parts[0]), int(parts[1])
    except Exception as exc:
        payload["last_error"] = str(exc)[:400]
    return payload


def start_background(home: Path, interval: int = 15) -> threading.Thread | None:
    if not enabled(home):
        return None

    def loop() -> None:
        while True:
            pull(home)
            checkout = checkout_path(home)
            if checkout.is_dir() and _checkout_dirty(checkout):
                publish(home, "Sync review decisions")
            threading.Event().wait(interval)

    thread = threading.Thread(target=loop, name="cfp-state-sync", daemon=True)
    thread.start()
    return thread
