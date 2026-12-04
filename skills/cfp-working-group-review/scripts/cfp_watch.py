#!/usr/bin/env python3
"""Resident package watcher state and notification for the CFP review skill.

The watcher itself is a connector-capable Harness agent thread. This runtime
does the deterministic scan, claim, release-envelope, and receipt bookkeeping so
multiple scheduled runs cannot create the same package twice.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from cfp_data import WG_SPECS, load_json, utc_now, write_json_atomic
import cfp_sync


DEFAULT_HOME = Path(os.environ.get("CFP_REVIEW_HOME", "~/.cfp-working-group-review")).expanduser()
CLAIM_TTL_SECONDS = 900


def watcher_path(home: Path) -> Path:
    return home / "watcher.json"


def watcher_role(home: Path) -> str:
    """Return "package" or "review-only" for this device.

    Shared-state sync lets every device serve a review page. Exactly one device
    should execute packages; the other runs with sync.watcher set to false.
    """

    if not cfp_sync.enabled(home):
        return "package"
    return "package" if cfp_sync.sync_settings(home)["watcher"] else "review-only"


def require_package_role(home: Path) -> None:
    if watcher_role(home) == "review-only":
        raise ValueError(
            "This device is configured as review-only (sync.watcher is false). "
            "Approve packages here and let the device that owns the watcher generate the documents."
        )


def read_watcher(home: Path) -> dict[str, Any]:
    data = load_json(watcher_path(home), {})
    return data if isinstance(data, dict) else {}


def register(
    home: Path,
    thread_id: str,
    schedule_id: str,
    t3_command: str = "t3",
    interval_seconds: int = 60,
) -> dict[str, Any]:
    require_package_role(home)
    thread_id = thread_id.strip()
    schedule_id = schedule_id.strip()
    if not thread_id:
        raise ValueError("A watcher thread id is required.")
    if not schedule_id:
        raise ValueError("A watcher schedule id is required.")
    payload = {
        "schema_version": 1,
        "thread_id": thread_id,
        "schedule_id": schedule_id,
        "t3_command": t3_command.strip() or "t3",
        "interval_seconds": max(60, int(interval_seconds)),
        "status": "active",
        "started_at": utc_now(),
        "updated_at": utc_now(),
    }
    write_json_atomic(watcher_path(home), payload)
    return payload


def stop(home: Path) -> dict[str, Any]:
    payload = read_watcher(home)
    payload["status"] = "stopped"
    payload["stopped_at"] = utc_now()
    payload["updated_at"] = utc_now()
    write_json_atomic(watcher_path(home), payload)
    return payload


def notify(home: Path, wg: str, manifest_hash: str) -> bool:
    """Best-effort immediate wake of the watcher thread; the schedule is the fallback."""

    if watcher_role(home) == "review-only":
        return False
    watcher = read_watcher(home)
    thread_id = str(watcher.get("thread_id", "")).strip()
    if not thread_id or watcher.get("status") != "active":
        return False
    command = str(watcher.get("t3_command", "t3")).strip() or "t3"
    message = (
        f"$cfp-working-group-review Watch: the review page approved the {WG_SPECS[wg]['code']} package "
        f"{manifest_hash[:12]}. Process it now, then stop."
    )
    try:
        completed = subprocess.run(
            [command, "thread", "send", thread_id, message, "--json"],
            capture_output=True,
            text=True,
            timeout=20,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return completed.returncode == 0


def package_dir(home: Path, wg: str) -> Path:
    return home / "state" / wg / "package"


def operator_notice_path(home: Path, wg: str) -> Path:
    return package_dir(home, wg) / "operator_notice.json"


def operator_receipt_path(home: Path, wg: str) -> Path:
    return package_dir(home, wg) / "operator_receipt.json"


def operator_notice_status(home: Path, wg: str) -> dict[str, Any]:
    notice = load_json(operator_notice_path(home, wg), {})
    if not isinstance(notice, dict) or not notice.get("manifest_hash"):
        return {}
    receipt = load_json(operator_receipt_path(home, wg), {})
    receipt = receipt if isinstance(receipt, dict) else {}
    sent = bool(
        notice.get("status") == "sent"
        or (receipt.get("manifest_hash") == notice.get("manifest_hash") and receipt.get("message_id"))
    )
    return {**notice, "sent": sent, "pending": not sent}


def pending_operator_notices(home: Path) -> list[dict[str, Any]]:
    notices: list[dict[str, Any]] = []
    for wg in sorted(WG_SPECS):
        status = operator_notice_status(home, wg)
        if not status or status["sent"]:
            continue
        batch = load_json(home / "state" / wg / "batch.json", {})
        batch = batch if isinstance(batch, dict) else {}
        if status.get("batch_fingerprint") and status.get("batch_fingerprint") != batch.get("batch_fingerprint"):
            continue
        notices.append(
            {
                "working_group": wg,
                "code": WG_SPECS[wg]["code"],
                "name": WG_SPECS[wg]["name"],
                "manifest_hash": status.get("manifest_hash", ""),
                "chat_id": status.get("chat_id", ""),
                "recipient": status.get("recipient", ""),
                "message": status.get("message", ""),
                "requested_by": status.get("requested_by", ""),
                "created_at": status.get("created_at", ""),
            }
        )
    return notices


def record_operator_message(home: Path, wg: str, message_id: str) -> dict[str, Any]:
    message_id = message_id.strip()
    if not message_id:
        raise ValueError("A Teams message id is required.")
    notice = operator_notice_status(home, wg)
    if not notice:
        raise ValueError(f"No operator notice exists for {wg}.")
    prior = load_json(operator_receipt_path(home, wg), {})
    prior = prior if isinstance(prior, dict) else {}
    if prior.get("message_id") and prior.get("message_id") != message_id:
        raise ValueError("A different operator notice message is already recorded. Do not send a second notice.")
    receipt = {
        "schema_version": 1,
        "kind": "operator_review_complete",
        "working_group": wg,
        "manifest_hash": notice.get("manifest_hash", ""),
        "message_id": message_id,
        "chat_id": notice.get("chat_id", ""),
        "recipient": notice.get("recipient", ""),
        "sent_at": utc_now(),
    }
    write_json_atomic(operator_receipt_path(home, wg), receipt)
    raw = load_json(operator_notice_path(home, wg), {})
    raw = raw if isinstance(raw, dict) else {}
    raw.update({"status": "sent", "message_id": message_id, "sent_at": receipt["sent_at"], "updated_at": utc_now()})
    write_json_atomic(operator_notice_path(home, wg), raw)
    if cfp_sync.enabled(home):
        cfp_sync.publish(home, f"Send {wg} operator notice")
    return receipt


def mark_operator_error(home: Path, wg: str, message: str) -> dict[str, Any]:
    raw = load_json(operator_notice_path(home, wg), {})
    if not isinstance(raw, dict) or not raw.get("manifest_hash"):
        raise ValueError(f"No operator notice exists for {wg}.")
    raw.update({"status": "error", "last_error": message.strip()[:2000], "updated_at": utc_now()})
    write_json_atomic(operator_notice_path(home, wg), raw)
    return raw


def notify_operator(home: Path, wg: str, manifest_hash: str) -> bool:
    """Best-effort wake so the package owner sends the review-complete notice."""

    if watcher_role(home) == "review-only":
        return False
    watcher = read_watcher(home)
    thread_id = str(watcher.get("thread_id", "")).strip()
    if not thread_id or watcher.get("status") != "active":
        return False
    command = str(watcher.get("t3_command", "t3")).strip() or "t3"
    message = (
        f"$cfp-working-group-review Watch: the review page staged the {WG_SPECS[wg]['code']} package "
        f"{manifest_hash[:12]} and queued the review-complete notice. Send it, then continue."
    )
    try:
        completed = subprocess.run(
            [command, "thread", "send", thread_id, message, "--json"],
            capture_output=True,
            text=True,
            timeout=20,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return completed.returncode == 0


def watch_state(home: Path, wg: str) -> dict[str, Any]:
    data = load_json(package_dir(home, wg) / "watch.json", {})
    return data if isinstance(data, dict) else {}


def _age_seconds(timestamp: str) -> float:
    try:
        value = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return float("inf")
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - value).total_seconds()


def package_status(home: Path, wg: str) -> dict[str, Any] | None:
    base = package_dir(home, wg)
    manifest = load_json(base / "manifest.json", {})
    approval = load_json(base / "approval.json", {})
    request = load_json(base / "generate_request.json", {})
    receipts = load_json(base / "receipts.json", {})
    receipt = load_json(base / "receipt.json", {})
    if not isinstance(manifest, dict) or not manifest.get("manifest_hash"):
        return None
    manifest = manifest
    approval = approval if isinstance(approval, dict) else {}
    request = request if isinstance(request, dict) else {}
    receipts = receipts if isinstance(receipts, dict) else {}
    receipt = receipt if isinstance(receipt, dict) else {}
    approved = (
        approval.get("stage") == "package"
        and approval.get("manifest_hash") == manifest.get("manifest_hash")
    )
    if not approved:
        return None
    documents = manifest.get("documents", []) if isinstance(manifest.get("documents"), list) else []
    recorded = receipts.get("documents", {}) if isinstance(receipts.get("documents"), dict) else {}
    pending = [
        document
        for document in documents
        if not (isinstance(recorded.get(str(document.get("submission_id"))), dict) and recorded[str(document.get("submission_id"))].get("doc_id"))
    ]
    complete = (
        receipt.get("manifest_hash") == manifest.get("manifest_hash")
        and not pending
        and receipts.get("manifest_hash") == manifest.get("manifest_hash")
    )
    state = watch_state(home, wg)
    claimed = (
        state.get("status") == "processing"
        and _age_seconds(str(state.get("claimed_at", ""))) < CLAIM_TTL_SECONDS
    )
    return {
        "working_group": wg,
        "code": WG_SPECS[wg]["code"],
        "name": WG_SPECS[wg]["name"],
        "manifest_hash": manifest.get("manifest_hash", ""),
        "batch_fingerprint": manifest.get("batch_fingerprint", ""),
        "documents_expected": len(documents),
        "documents_recorded": len(recorded),
        "documents_pending": len(pending),
        "pending_submission_ids": [str(document.get("submission_id")) for document in pending],
        "ready_for_message": not pending,
        "complete": complete,
        "watch": state,
        "claimed": claimed,
        "request_source": request.get("source", ""),
    }


def scan(home: Path, include_claimed: bool = False) -> dict[str, Any]:
    if cfp_sync.enabled(home):
        cfp_sync.pull(home)
    if watcher_role(home) == "review-only":
        return {"ok": True, "pending": [], "notices": [], "count": 0, "watcher_role": "review-only"}
    packages = []
    for wg in WG_SPECS:
        status = package_status(home, wg)
        if not status or status["complete"]:
            continue
        if status["claimed"] and not include_claimed:
            continue
        packages.append(status)
    return {
        "ok": True,
        "pending": packages,
        "notices": pending_operator_notices(home),
        "count": len(packages),
        "watcher_role": "package",
    }


def claim(home: Path, wg: str, watcher_id: str) -> bool:
    require_package_role(home)
    base = package_dir(home, wg)
    base.mkdir(parents=True, exist_ok=True)
    lock_path = base / ".watch.lock"
    with lock_path.open("a+") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        status = package_status(home, wg)
        if not status:
            return False
        state = watch_state(home, wg)
        if (
            state.get("status") == "processing"
            and state.get("claim_id") != watcher_id
            and _age_seconds(str(state.get("claimed_at", ""))) < CLAIM_TTL_SECONDS
        ):
            return False
        state.update(
            {
                "schema_version": 1,
                "status": "processing",
                "claim_id": watcher_id,
                "claimed_at": utc_now(),
                "attempts": int(state.get("attempts", 0)) + 1,
                "last_error": "",
            }
        )
        write_json_atomic(base / "watch.json", state)
        return True


def mark_error(home: Path, wg: str, watcher_id: str, message: str) -> dict[str, Any]:
    base = package_dir(home, wg)
    state = watch_state(home, wg)
    if state.get("claim_id") not in {None, "", watcher_id}:
        raise ValueError("Another watcher claims this package.")
    state.update(
        {
            "schema_version": 1,
            "status": "error",
            "claim_id": watcher_id,
            "last_error": message.strip()[:2000],
            "failed_at": utc_now(),
        }
    )
    write_json_atomic(base / "watch.json", state)
    return state


def mark_done(home: Path, wg: str, watcher_id: str) -> dict[str, Any]:
    base = package_dir(home, wg)
    status = package_status(home, wg)
    if not status:
        raise ValueError("No approved package is available for this working group.")
    if status["documents_pending"]:
        raise ValueError("Documents are still pending. Record every created Google Doc before marking the watcher done.")
    if not status["ready_for_message"]:
        raise ValueError("The package is not ready for its message yet.")
    state = watch_state(home, wg)
    state.update(
        {
            "schema_version": 1,
            "status": "complete",
            "claim_id": watcher_id,
            "completed_at": utc_now(),
            "last_error": "",
        }
    )
    write_json_atomic(base / "watch.json", state)
    try:
        if cfp_sync.enabled(home):
            cfp_sync.publish(home, f"Complete {wg} package")
    except Exception:
        pass
    return state


def release_envelope(home: Path, wg: str) -> dict[str, Any]:
    from cfp_review import release

    return release(home, wg, "package")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=DEFAULT_HOME)
    sub = parser.add_subparsers(dest="command", required=True)

    scan_parser = sub.add_parser("scan", help="List approved packages that still need documents")
    scan_parser.add_argument("--include-claimed", action="store_true")

    claim_parser = sub.add_parser("claim", help="Claim one package for this watcher run")
    claim_parser.add_argument("--wg", required=True, choices=sorted(WG_SPECS))
    claim_parser.add_argument("--watcher", required=True)

    release_parser = sub.add_parser("release", help="Print the authorized package envelope")
    release_parser.add_argument("--wg", required=True, choices=sorted(WG_SPECS))

    done_parser = sub.add_parser("done", help="Record a completed package")
    done_parser.add_argument("--wg", required=True, choices=sorted(WG_SPECS))
    done_parser.add_argument("--watcher", required=True)

    error_parser = sub.add_parser("error", help="Record a watcher failure and leave the package retryable")
    error_parser.add_argument("--wg", required=True, choices=sorted(WG_SPECS))
    error_parser.add_argument("--watcher", required=True)
    error_parser.add_argument("--message", required=True)

    register_parser = sub.add_parser("register", help="Record the dedicated watcher thread and schedule")
    register_parser.add_argument("--thread-id", required=True)
    register_parser.add_argument("--schedule-id", required=True)
    register_parser.add_argument("--t3-command", default="t3")
    register_parser.add_argument("--interval-seconds", type=int, default=60)

    sub.add_parser("stop", help="Mark the watcher stopped")

    notify_parser = sub.add_parser("notify", help="Wake the watcher thread for an approved package")
    notify_parser.add_argument("--wg", required=True, choices=sorted(WG_SPECS))
    notify_parser.add_argument("--manifest-hash", required=True)

    notice_done_parser = sub.add_parser("notice-done", help="Record a sent review-complete notice to the operator")
    notice_done_parser.add_argument("--wg", required=True, choices=sorted(WG_SPECS))
    notice_done_parser.add_argument("--message-id", required=True)

    notice_error_parser = sub.add_parser("notice-error", help="Leave the review-complete notice retryable")
    notice_error_parser.add_argument("--wg", required=True, choices=sorted(WG_SPECS))
    notice_error_parser.add_argument("--message", required=True)
    return parser


def print_json(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=True, indent=2))


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    home = args.home.expanduser()
    try:
        if args.command == "scan":
            print_json(scan(home, args.include_claimed))
            return 0
        if args.command == "claim":
            claimed = claim(home, args.wg, args.watcher)
            print_json({"ok": claimed, "working_group": args.wg, "status": package_status(home, args.wg)})
            return 0 if claimed else 3
        if args.command == "release":
            print_json(release_envelope(home, args.wg))
            return 0
        if args.command == "done":
            print_json(mark_done(home, args.wg, args.watcher))
            return 0
        if args.command == "error":
            print_json(mark_error(home, args.wg, args.watcher, args.message))
            return 0
        if args.command == "register":
            print_json(register(home, args.thread_id, args.schedule_id, args.t3_command, args.interval_seconds))
            return 0
        if args.command == "stop":
            print_json(stop(home))
            return 0
        if args.command == "notify":
            print_json({"ok": notify(home, args.wg, args.manifest_hash)})
            return 0
        if args.command == "notice-done":
            print_json(record_operator_message(home, args.wg, args.message_id))
            return 0
        if args.command == "notice-error":
            print_json(mark_operator_error(home, args.wg, args.message))
            return 0
    except (ValueError, OSError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
