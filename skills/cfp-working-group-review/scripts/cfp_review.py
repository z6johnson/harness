#!/usr/bin/env python3
"""CLI for the portable, n8n-free CFP working-group review workflow."""

from __future__ import annotations

import argparse
import json
import os
import secrets
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from cfp_data import (
    WG_SPECS,
    accepted_submissions,
    apply_scores,
    document_title,
    load_json,
    load_submissions,
    object_hash,
    render_doc,
    review_progress,
    review_record_complete,
    score_template,
    sha256_text,
    utc_now,
    validate_scores,
    wg_meta,
    write_json_atomic,
    write_text_atomic,
)
from harness_check import print_report, run_checks
from review_web import ReviewApplication, ReviewHub, render_review_page, serve
from workspace_defaults import default_config, load_effective_config


SKILL_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_HOME = Path(os.environ.get("CFP_REVIEW_HOME", "~/.cfp-working-group-review")).expanduser()


def _now_slug() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def config_path(home: Path) -> Path:
    return home / "config.json"


def wg_dir(home: Path, wg: str) -> Path:
    return home / "state" / wg


def inbox_dir(home: Path, wg: str) -> Path:
    return home / "inbox" / wg


def init_config(home: Path, force: bool = False) -> Path:
    home.mkdir(parents=True, exist_ok=True)
    path = config_path(home)
    if path.exists() and not force:
        raise FileExistsError(f"Config already exists: {path}. Use --force to replace it.")
    config = default_config()
    write_json_atomic(path, config)
    for wg in WG_SPECS:
        inbox_dir(home, wg).mkdir(parents=True, exist_ok=True)
        wg_dir(home, wg).mkdir(parents=True, exist_ok=True)
    return path


def require_config(home: Path) -> dict[str, Any]:
    path = config_path(home)
    return load_effective_config(path)


def wg_config(config: dict[str, Any], wg: str) -> dict[str, Any]:
    groups = config.get("working_groups", {})
    value = groups.get(wg) if isinstance(groups, dict) else None
    if not isinstance(value, dict):
        raise ValueError(f"Missing working_groups.{wg} in config.json.")
    return value


def default_csv(home: Path, wg: str) -> Path:
    folder = inbox_dir(home, wg)
    files = sorted(folder.glob("*.csv")) if folder.is_dir() else []
    if len(files) == 1:
        return files[0]
    if not files:
        raise ValueError(f"No CSV in {folder}. Put exactly one WG CSV there or pass --csv.")
    raise ValueError(f"Multiple CSVs in {folder}. Pass the intended file with --csv.")


def default_scores(home: Path, wg: str) -> Path:
    return wg_dir(home, wg) / "scores.json"


def _batch_fingerprint(csv_hash: str, submissions: list[dict[str, Any]]) -> str:
    payload = []
    for submission in submissions:
        payload.append(
            {
                "id": submission["id"],
                "name": submission["name"],
                "proposal_sha256": sha256_text(str(submission["proposal"])),
                "title": submission["title"],
                "subtitle": submission["subtitle"],
                "scores": submission["scores"],
                "total": submission["total"],
                "ai": submission["ai"],
                "fit": submission["fit"],
                "flags": submission["flags"],
            }
        )
    return object_hash({"csv_sha256": csv_hash, "submissions": payload})


def _archive_current(home: Path, wg: str) -> Path | None:
    source = wg_dir(home, wg)
    if not source.exists() or not any(source.iterdir()):
        return None
    target = source / "history" / f"{_now_slug()}-{secrets.token_hex(3)}"
    target.mkdir(parents=True, exist_ok=False)
    for entry in source.iterdir():
        if entry.name == "history":
            continue
        destination = target / entry.name
        if entry.is_dir():
            shutil.copytree(entry, destination)
        else:
            shutil.copy2(entry, destination)
    for entry in source.iterdir():
        if entry.name == "history":
            continue
        if entry.is_dir():
            shutil.rmtree(entry)
        else:
            entry.unlink()
    return target


def folder_url(folder_id: str) -> str:
    return f"https://drive.google.com/drive/folders/{folder_id}"


def _teams_message_lines(lines: list[str]) -> str:
    return "\n".join(lines).strip() + "\n"


def prepare_review(home: Path, wg: str, csv_path: Path, scores_path: Path, new_batch: bool) -> dict[str, Any]:
    meta = wg_meta(wg)
    submissions_raw, csv_meta = load_submissions(csv_path, wg)
    raw_scores = load_json(scores_path, None)
    if raw_scores is None:
        raise ValueError(f"Score file not found: {scores_path}. Run score-template first.")
    scores = validate_scores(submissions_raw, raw_scores)
    submissions = apply_scores(submissions_raw, scores, wg)
    fingerprint = _batch_fingerprint(csv_meta["csv_sha256"], submissions)
    directory = wg_dir(home, wg)
    directory.mkdir(parents=True, exist_ok=True)
    batch_path = directory / "batch.json"
    existing_batch = load_json(batch_path, {})
    existing_fingerprint = str(existing_batch.get("batch_fingerprint", "")) if isinstance(existing_batch, dict) else ""
    existing_decisions = load_json(directory / "decisions.json", {})
    has_review_state = bool(existing_decisions) or (directory / "package" / "manifest.json").exists()
    if existing_fingerprint and existing_fingerprint != fingerprint:
        if has_review_state and not new_batch:
            raise ValueError(
                "This WG already has a different review batch. Pass --new-batch to archive it and start over."
            )
        archive = _archive_current(home, wg)
        if archive:
            print(f"Archived previous batch to {archive}", file=sys.stderr)

    config = require_config(home)
    group = wg_config(config, wg)
    review_config = config.get("review", {}) if isinstance(config.get("review"), dict) else {}
    teams = config.get("teams", {}) if isinstance(config.get("teams"), dict) else {}
    base_url = str(review_config.get("base_url", "")).strip().rstrip("/")
    chat_id = str(teams.get("review_chat_id", "")).strip()
    input_folder_id = str(group.get("input_folder_id", "")).strip()
    if not base_url:
        raise ValueError("review.base_url is required before preparing a review link.")
    if not chat_id:
        raise ValueError("teams.review_chat_id is required before preparing a review link.")
    if not input_folder_id:
        raise ValueError(f"working_groups.{wg}.input_folder_id is required before preparing a review link.")
    token = str(existing_batch.get("review_token", "")) if existing_fingerprint == fingerprint else ""
    token = token or secrets.token_urlsafe(24)
    review_url = f"{base_url}/r/{token}/"
    folder_link = folder_url(input_folder_id)
    message = _teams_message_lines(
        [
            f"{meta['code']} review is ready for {len(submissions)} submissions.",
            f"Open the {meta['code']} review: {review_url}",
            f"Source folder: {folder_link}",
        ]
    )
    core = {
        "schema_version": 1,
        "stage": "review",
        "working_group": {"code": meta["code"], "name": meta["name"], "key": wg},
        "batch_fingerprint": fingerprint,
        "review_url": review_url,
        "page_sha256": "",
        "teams": {"chat_id": chat_id, "message": message},
        "actions": [{"type": "teams_message_send", "chat_id": chat_id, "message": message}],
    }
    page = render_review_page(wg, submissions, fingerprint, csv_meta.get("excluded", []))
    core["page_sha256"] = sha256_text(page)
    manifest_hash = object_hash(core)
    manifest = dict(core)
    manifest["manifest_hash"] = manifest_hash
    manifest["generated_at"] = utc_now()
    manifest["approval_prompt"] = (
        f"Send one Teams review alert to chat {chat_id} for {meta['code']} with {len(submissions)} submissions? "
        f"Manifest {manifest_hash}."
    )

    previous_approval = load_json(directory / "review" / "approval.json", {})
    if isinstance(previous_approval, dict) and previous_approval.get("manifest_hash") not in {None, manifest_hash}:
        (directory / "review" / "approval.json").unlink(missing_ok=True)
        (directory / "review" / "receipt.json").unlink(missing_ok=True)

    write_json_atomic(
        batch_path,
        {
            "schema_version": 1,
            "working_group": wg,
            "batch_fingerprint": fingerprint,
            "review_token": token,
            "csv_name": csv_meta["csv_name"],
            "csv_sha256": csv_meta["csv_sha256"],
            "excluded": csv_meta.get("excluded", []),
            "submission_count": len(submissions),
            "created_at": existing_batch.get("created_at", utc_now()) if existing_fingerprint == fingerprint else utc_now(),
            "updated_at": utc_now(),
            "submissions": submissions,
        },
    )
    write_json_atomic(directory / "scores.json", raw_scores)
    write_text_atomic(directory / "review.html", page)
    write_json_atomic(directory / "review_manifest.json", manifest)
    write_json_atomic(
        directory / "review" / "manifest.json",
        manifest,
    )
    return manifest


def stage_paths(home: Path, wg: str, stage: str) -> tuple[Path, Path, Path]:
    base = wg_dir(home, wg)
    if stage == "review":
        return base / "review" / "manifest.json", base / "review" / "approval.json", base / "review" / "receipt.json"
    if stage == "package":
        return base / "package" / "manifest.json", base / "package" / "approval.json", base / "package" / "receipt.json"
    raise ValueError(f"Unknown stage: {stage}")


def require_batch(home: Path, wg: str) -> dict[str, Any]:
    batch = load_json(wg_dir(home, wg) / "batch.json", None)
    if not isinstance(batch, dict) or not batch.get("batch_fingerprint"):
        raise ValueError(f"No prepared review batch for {wg}. Run prepare-review first.")
    return batch


def prepare_package(home: Path, wg: str) -> dict[str, Any]:
    meta = wg_meta(wg)
    batch = require_batch(home, wg)
    directory = wg_dir(home, wg)
    decisions = load_json(directory / "decisions.json", {})
    if not isinstance(decisions, dict):
        raise ValueError("decisions.json must contain an object.")
    submissions = batch.get("submissions", [])
    if not isinstance(submissions, list) or not submissions:
        raise ValueError("The current batch has no submissions.")
    unreviewed = [str(item["id"]) for item in submissions if not review_record_complete(decisions.get(str(item["id"])))]
    if unreviewed:
        raise ValueError("Every submission must be reviewed before preparing the package. Unreviewed: " + ", ".join(unreviewed))
    accepted = accepted_submissions(submissions, decisions)
    no_action = not accepted
    config = require_config(home)
    group = wg_config(config, wg)
    teams = config.get("teams", {}) if isinstance(config.get("teams"), dict) else {}
    chat_id = str(teams.get("review_chat_id", "")).strip()
    output_folder_id = str(group.get("output_folder_id", "")).strip()
    if not chat_id and not no_action:
        raise ValueError("teams.review_chat_id is required before preparing a package.")
    if not output_folder_id:
        raise ValueError(f"working_groups.{wg}.output_folder_id is required before preparing a package.")
    package_dir = directory / "package"
    docs_dir = package_dir / "docs"
    if docs_dir.exists():
        shutil.rmtree(docs_dir)
    docs_dir.mkdir(parents=True, exist_ok=True)

    documents: list[dict[str, Any]] = []
    for submission in accepted:
        submission_id = str(submission["id"])
        record = decisions[submission_id]
        content = render_doc(submission, record, wg)
        filename = f"{submission_id}.html"
        write_text_atomic(docs_dir / filename, content)
        documents.append(
            {
                "submission_id": submission_id,
                "doc_title": submission["doc_title"],
                "folder_id": output_folder_id,
                "content_file": filename,
                "content_sha256": sha256_text(content),
                "decision": record.get("decision"),
                "validation": "Agrees with AI" if record.get("decision") == submission["ai"] else "Overrides AI",
                "ai_score": submission["total"],
                "ai_recommendation": submission["ai"],
            }
        )

    folder_link = folder_url(output_folder_id)
    message = "" if no_action else _teams_message_lines(
        [
            f"{meta['code']} package is ready with {len(documents)} accepted submission{'s' if len(documents) != 1 else ''}.",
            f"Open the output folder: {folder_link}",
        ]
    )
    core = {
        "schema_version": 1,
        "stage": "package",
        "working_group": {"code": meta["code"], "name": meta["name"], "key": wg},
        "batch_fingerprint": batch["batch_fingerprint"],
        "folder_id": output_folder_id,
        "folder_url": folder_link,
        "documents": documents,
        "no_action": no_action,
        "teams": {} if no_action else {"chat_id": chat_id, "message": message},
        "actions": [] if no_action else ([{"type": "google_doc_create", **document} for document in documents] + [{"type": "teams_message_send", "chat_id": chat_id, "message": message}]),
    }
    manifest_hash = object_hash(core)
    manifest = dict(core)
    manifest["manifest_hash"] = manifest_hash
    manifest["generated_at"] = utc_now()
    manifest["reviewed_submission_count"] = len(submissions)
    manifest["accepted_submission_count"] = len(documents)
    manifest["approval_prompt"] = (
        f"{meta['code']} has no accepted submissions. No Docs or Teams package message will be created."
        if no_action
        else (
            f"Release the {meta['code']} package: create {len(documents)} Google Doc{'s' if len(documents) != 1 else ''} "
            f"in output folder {output_folder_id}, then send one Teams package message to chat {chat_id}? "
            f"Manifest {manifest_hash}."
        )
    )
    previous = load_json(package_dir / "manifest.json", {})
    previous_hash = str(previous.get("manifest_hash", "")) if isinstance(previous, dict) else ""
    if previous_hash and previous_hash != manifest_hash:
        prior_receipts = read_receipts(home, wg)
        if prior_receipts.get("documents"):
            raise ValueError(
                "The package changed after Google Docs were recorded. Do not create a second set. "
                "Restore the prior manifest/config or start a deliberate new batch after reconciling the folder."
            )
        (package_dir / "approval.json").unlink(missing_ok=True)
        (package_dir / "receipt.json").unlink(missing_ok=True)
        (package_dir / "receipts.json").unlink(missing_ok=True)
    write_json_atomic(package_dir / "manifest.json", manifest)
    return manifest


def approve(home: Path, wg: str, stage: str, manifest_hash: str, approved_by: str, note: str) -> dict[str, Any]:
    manifest_path, approval_path, _ = stage_paths(home, wg, stage)
    manifest = load_json(manifest_path, None)
    if not isinstance(manifest, dict):
        raise ValueError(f"No {stage} manifest for {wg}. Prepare that stage first.")
    expected = str(manifest.get("manifest_hash", ""))
    if not expected:
        raise ValueError("The manifest has no hash.")
    if manifest_hash != expected:
        raise ValueError(
            "Approval hash does not match the current manifest. Nothing was approved. "
            "Show the user the current manifest summary and ask again."
        )
    approved_by = approved_by.strip()
    if not approved_by:
        raise ValueError("--approved-by must name the person who approved the manifest.")
    approval = {
        "schema_version": 1,
        "stage": stage,
        "working_group": wg,
        "manifest_hash": expected,
        "approved_by": approved_by,
        "approved_at": utc_now(),
        "note": note.strip(),
        "action_count": len(manifest.get("actions", [])),
        "approval_prompt": manifest.get("approval_prompt", ""),
    }
    existing = load_json(approval_path, {})
    if isinstance(existing, dict) and existing.get("manifest_hash") == expected:
        return existing
    write_json_atomic(approval_path, approval)
    return approval


def load_approval(home: Path, wg: str, stage: str, manifest: dict[str, Any]) -> dict[str, Any]:
    _, approval_path, _ = stage_paths(home, wg, stage)
    approval = load_json(approval_path, None)
    if not isinstance(approval, dict):
        raise ValueError(f"No recorded {stage} approval. Ask for one approval of manifest {manifest.get('manifest_hash', '')} first.")
    if approval.get("manifest_hash") != manifest.get("manifest_hash"):
        raise ValueError("The recorded approval belongs to a different manifest. Re-prepare and ask for approval again.")
    if approval.get("stage") != stage:
        raise ValueError("The recorded approval has the wrong stage.")
    return approval


def _receipts_path(home: Path, wg: str) -> Path:
    return wg_dir(home, wg) / "package" / "receipts.json"


def read_receipts(home: Path, wg: str) -> dict[str, Any]:
    data = load_json(_receipts_path(home, wg), {})
    if not isinstance(data, dict):
        data = {}
    data.setdefault("documents", {})
    return data


def release(home: Path, wg: str, stage: str) -> dict[str, Any]:
    manifest_path, _, receipt_path = stage_paths(home, wg, stage)
    manifest = load_json(manifest_path, None)
    if not isinstance(manifest, dict):
        raise ValueError(f"No {stage} manifest for {wg}. Prepare that stage first.")
    if stage == "package" and manifest.get("no_action"):
        return {
            "ok": True,
            "stage": "package",
            "working_group": wg,
            "manifest_hash": manifest["manifest_hash"],
            "no_action": True,
            "message": "No accepted submissions. No Google Docs or Teams package message are required.",
        }
    approval = load_approval(home, wg, stage, manifest)
    receipt = load_json(receipt_path, {})
    if isinstance(receipt, dict) and receipt.get("message_id"):
        return {
            "ok": True,
            "already_released": True,
            "stage": stage,
            "working_group": wg,
            "manifest_hash": manifest["manifest_hash"],
            "message_id": receipt["message_id"],
        }
    if stage == "review":
        return {
            "ok": True,
            "stage": "review",
            "working_group": wg,
            "manifest_hash": manifest["manifest_hash"],
            "approval": approval,
            "actions": manifest.get("actions", []),
        }

    receipts = read_receipts(home, wg)
    if receipts.get("manifest_hash") not in {None, manifest.get("manifest_hash")}:
        raise ValueError("Doc receipts belong to a different package manifest. Reconcile before releasing.")
    recorded = receipts.get("documents", {}) if isinstance(receipts.get("documents"), dict) else {}
    pending: list[dict[str, Any]] = []
    for document in manifest.get("documents", []):
        prior = recorded.get(str(document["submission_id"]))
        if isinstance(prior, dict) and prior.get("doc_id"):
            continue
        pending.append(
            {
                "type": "google_doc_create",
                "submission_id": document["submission_id"],
                "doc_title": document["doc_title"],
                "folder_id": document["folder_id"],
                "content_path": str(wg_dir(home, wg) / "package" / "docs" / document["content_file"]),
                "content_sha256": document["content_sha256"],
            }
        )
    return {
        "ok": True,
        "stage": "package",
        "working_group": wg,
        "manifest_hash": manifest["manifest_hash"],
        "approval": approval,
        "pending_documents": pending,
        "teams_message": {
            "chat_id": manifest["teams"]["chat_id"],
            "message": manifest["teams"]["message"],
        },
        "recorded_document_count": len(recorded),
        "ready_for_message": len(pending) == 0,
    }


def record_doc(home: Path, wg: str, submission_id: str, doc_id: str, doc_url: str, title: str) -> dict[str, Any]:
    manifest_path, _, _ = stage_paths(home, wg, "package")
    manifest = load_json(manifest_path, None)
    if not isinstance(manifest, dict):
        raise ValueError("No package manifest. Prepare the package first.")
    load_approval(home, wg, "package", manifest)
    expected = {str(document["submission_id"]): document for document in manifest.get("documents", [])}
    if submission_id not in expected:
        raise ValueError(f"{submission_id} is not an accepted document in the current manifest.")
    document = expected[submission_id]
    if title and title.strip() != document["doc_title"]:
        raise ValueError("The created Google Doc title does not match the approved manifest.")
    doc_id = doc_id.strip()
    doc_url = doc_url.strip()
    if not doc_id or not doc_url.startswith("https://"):
        raise ValueError("--doc-id and an https --doc-url are required.")
    receipts = read_receipts(home, wg)
    documents = receipts.get("documents", {})
    if not isinstance(documents, dict):
        documents = {}
    if receipts.get("manifest_hash") not in {None, manifest.get("manifest_hash")}:
        raise ValueError("Doc receipts belong to a different package manifest. Reconcile before recording.")
    prior = documents.get(submission_id)
    if isinstance(prior, dict) and prior.get("doc_id") and prior.get("doc_id") != doc_id:
        raise ValueError("A different Google Doc is already recorded for this submission. Do not create a duplicate.")
    documents[submission_id] = {
        "doc_id": doc_id,
        "doc_url": doc_url,
        "doc_title": document["doc_title"],
        "folder_id": document["folder_id"],
        "content_sha256": document["content_sha256"],
        "recorded_at": prior.get("recorded_at", utc_now()) if isinstance(prior, dict) else utc_now(),
    }
    receipts["documents"] = documents
    receipts["manifest_hash"] = manifest["manifest_hash"]
    receipts["updated_at"] = utc_now()
    write_json_atomic(_receipts_path(home, wg), receipts)
    return {"ok": True, "submission_id": submission_id, "receipt": documents[submission_id], "recorded": len(documents), "expected": len(expected)}


def record_message(home: Path, wg: str, stage: str, message_id: str) -> dict[str, Any]:
    manifest_path, _, receipt_path = stage_paths(home, wg, stage)
    manifest = load_json(manifest_path, None)
    if not isinstance(manifest, dict):
        raise ValueError(f"No {stage} manifest for {wg}.")
    load_approval(home, wg, stage, manifest)
    message_id = message_id.strip()
    if not message_id:
        raise ValueError("--message-id is required.")
    if stage == "package":
        receipts = read_receipts(home, wg)
        if receipts.get("manifest_hash") not in {None, manifest.get("manifest_hash")}:
            raise ValueError("Doc receipts belong to a different package manifest. Reconcile before sending.")
        expected = {str(document["submission_id"]) for document in manifest.get("documents", [])}
        recorded = set((receipts.get("documents") or {}).keys())
        missing = sorted(expected - recorded)
        if missing:
            raise ValueError("Record every created Google Doc before recording the package message. Missing: " + ", ".join(missing))
    receipt = {
        "schema_version": 1,
        "stage": stage,
        "working_group": wg,
        "manifest_hash": manifest["manifest_hash"],
        "message_id": message_id,
        "sent_at": utc_now(),
        "chat_id": manifest.get("teams", {}).get("chat_id", ""),
    }
    write_json_atomic(receipt_path, receipt)
    return receipt


def status(home: Path, wg: str | None) -> dict[str, Any]:
    result: dict[str, Any] = {"home": str(home), "config": str(config_path(home)), "working_groups": {}}
    keys = [wg] if wg else list(WG_SPECS)
    for key in keys:
        directory = wg_dir(home, key)
        batch = load_json(directory / "batch.json", {})
        decisions = load_json(directory / "decisions.json", {})
        manifest = load_json(directory / "package" / "manifest.json", {})
        approval = load_json(directory / "package" / "approval.json", {})
        receipts = read_receipts(home, key) if directory.exists() else {"documents": {}}
        receipt = load_json(directory / "package" / "receipt.json", {})
        submissions = batch.get("submissions", []) if isinstance(batch, dict) else []
        progress = review_progress(submissions, decisions) if isinstance(submissions, list) else None
        no_action = bool(isinstance(manifest, dict) and manifest.get("no_action"))
        result["working_groups"][key] = {
            "code": WG_SPECS[key]["code"],
            "name": WG_SPECS[key]["name"],
            "batch_fingerprint": batch.get("batch_fingerprint", "") if isinstance(batch, dict) else "",
            "progress": progress,
            "package_manifest_hash": manifest.get("manifest_hash", "") if isinstance(manifest, dict) else "",
            "package_approved": bool(
                isinstance(manifest, dict)
                and manifest.get("manifest_hash")
                and isinstance(approval, dict)
                and approval.get("manifest_hash") == manifest.get("manifest_hash")
            ),
            "documents_recorded": len(receipts.get("documents", {})) if isinstance(receipts.get("documents"), dict) else 0,
            "documents_expected": len(manifest.get("documents", [])) if isinstance(manifest, dict) else 0,
            "complete": bool(
                no_action
                or (
                    isinstance(manifest, dict)
                    and manifest.get("manifest_hash")
                    and isinstance(receipt, dict)
                    and receipt.get("manifest_hash") == manifest.get("manifest_hash")
                    and isinstance(receipts, dict)
                    and receipts.get("manifest_hash") == manifest.get("manifest_hash")
                    and len(receipts.get("documents", {})) == len(manifest.get("documents", []))
                )
            ),
            "no_action": no_action,
        }
    return result


def _batch_is_terminal(home: Path, wg: str) -> bool:
    directory = wg_dir(home, wg)
    manifest = load_json(directory / "package" / "manifest.json", {})
    if not isinstance(manifest, dict) or not manifest.get("manifest_hash"):
        return False
    if manifest.get("no_action"):
        return True
    receipt = load_json(directory / "package" / "receipt.json", {})
    return isinstance(receipt, dict) and receipt.get("manifest_hash") == manifest.get("manifest_hash")


def run_week(
    home: Path,
    wgs: list[str],
    new_batch: bool,
    csv_overrides: dict[str, Path] | None = None,
) -> dict[str, Any]:
    """Run the deterministic weekly pipeline from local Input copies to package staging."""

    preflight = run_checks(config_path(home), home, SKILL_ROOT)
    report: dict[str, Any] = {
        "ok": bool(preflight["ok"]),
        "preflight": {
            "failures": preflight["failures"],
            "warnings": preflight["warnings"],
            "checks": preflight["checks"],
        },
        "working_groups": {},
    }
    if not preflight["ok"]:
        report["next"] = "Resolve the environment blockers, then say Review this week again."
        return report

    for wg in wgs:
        meta = wg_meta(wg)
        directory = wg_dir(home, wg)
        try:
            csv_path = (csv_overrides or {}).get(wg) or default_csv(home, wg)
        except ValueError as exc:
            report["working_groups"][wg] = {
                "code": meta["code"],
                "name": meta["name"],
                "phase": "no_csv" if str(exc).startswith("No CSV in") else "needs_attention",
                "message": str(exc),
            }
            continue

        submissions, csv_meta = load_submissions(csv_path, wg)
        excluded = csv_meta.get("excluded", [])
        batch = load_json(directory / "batch.json", {})
        batch = batch if isinstance(batch, dict) else {}
        decisions = load_json(directory / "decisions.json", {})
        decisions = decisions if isinstance(decisions, dict) else {}
        same_input = bool(batch) and batch.get("csv_sha256") == csv_meta["csv_sha256"]
        archived: Path | None = None
        if batch and not same_input:
            old_submissions = batch.get("submissions", [])
            old_progress = review_progress(old_submissions, decisions) if isinstance(old_submissions, list) else None
            has_open_work = bool(
                (old_progress and old_progress["awaiting"])
                or (decisions and not _batch_is_terminal(home, wg))
            )
            if has_open_work and not new_batch:
                report["working_groups"][wg] = {
                    "code": meta["code"],
                    "name": meta["name"],
                    "phase": "active_review" if old_progress and old_progress["awaiting"] else "open_package",
                    "message": "A new CSV was found, but the previous batch still has open review or package work. Finish it or start a new review batch.",
                    "awaiting": old_progress["awaiting"] if old_progress else 0,
                }
                continue
            archived = _archive_current(home, wg)
            batch = {}

        scores_path = default_scores(home, wg)
        raw_scores = load_json(scores_path, None)
        if raw_scores is None or (batch and not same_input):
            template_path = directory / "scores.template.json"
            write_json_atomic(template_path, score_template(submissions, wg))
            report["working_groups"][wg] = {
                "code": meta["code"],
                "name": meta["name"],
                "phase": "needs_scoring",
                "csv_names": [csv_path.name],
                "submission_count": len(submissions),
                "csv_sha256": csv_meta["csv_sha256"],
                "excluded": excluded,
                "template_path": str(template_path),
                "score_path": str(scores_path),
                "archived_previous_batch": str(archived) if archived else "",
                "next": "The private scoring record is incomplete. Complete scoring through the runtime, then say Continue.",
            }
            continue

        try:
            validate_scores(submissions, raw_scores)
        except ValueError as exc:
            template_path = directory / "scores.template.json"
            if not template_path.exists():
                write_json_atomic(template_path, score_template(submissions, wg))
            report["working_groups"][wg] = {
                "code": meta["code"],
                "name": meta["name"],
                "phase": "needs_scoring",
                "csv_names": [csv_path.name],
                "submission_count": len(submissions),
                "template_path": str(template_path),
                "score_path": str(scores_path),
                "error": str(exc),
                "next": "Correct the private scoring record, then say Continue.",
            }
            continue

        review_manifest = prepare_review(home, wg, csv_path, scores_path, False)
        current_batch = require_batch(home, wg)
        current_decisions = load_json(directory / "decisions.json", {})
        current_decisions = current_decisions if isinstance(current_decisions, dict) else {}
        progress = review_progress(current_batch.get("submissions", []), current_decisions)
        result: dict[str, Any] = {
            "code": meta["code"],
            "name": meta["name"],
            "csv_names": [csv_path.name],
            "submission_count": len(submissions),
            "excluded": excluded,
            "review_url": review_manifest["review_url"],
            "review_manifest_hash": review_manifest["manifest_hash"],
            "review_message": review_manifest["teams"]["message"],
            "review_approval_prompt": review_manifest["approval_prompt"],
            "progress": progress,
        }
        if progress["awaiting"]:
            result.update({
                "phase": "awaiting_review",
                "next": "Send the review link after its one approval. Say Continue after every submission is reviewed.",
            })
        else:
            package = prepare_package(home, wg)
            if package.get("no_action"):
                result.update({
                    "phase": "no_action",
                    "message": "Every submission was rejected. No Google Docs or Teams package message will be created.",
                    "next": "No further action for this working group.",
                })
            else:
                result.update({
                    "phase": "ready_for_package",
                    "accepted_submission_count": package["accepted_submission_count"],
                    "package_manifest_hash": package["manifest_hash"],
                    "package_approval_prompt": package["approval_prompt"],
                    "next": "Ask for one package approval, then create only the accepted Docs.",
                })
        report["working_groups"][wg] = result

    report["next"] = "Follow the phase returned for each working group. You can repeat Review this week or Continue as work advances."
    return report


def print_json(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=True, indent=2))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=DEFAULT_HOME, help="State/config root (default: CFP_REVIEW_HOME or ~/.cfp-working-group-review)")
    sub = parser.add_subparsers(dest="command", required=True)

    init = sub.add_parser("init", help="Create config.json and local state folders")
    init.add_argument("--force", action="store_true", help="Replace an existing config")

    preflight = sub.add_parser("preflight", help="Check the Harness settings and required connectors")
    preflight.add_argument("--json", action="store_true")

    weekly = sub.add_parser("run-week", help="Run preflight, intake, scoring validation, review, and package staging")
    weekly.add_argument("--wg", action="append", choices=sorted(WG_SPECS), help="Limit to one or more working groups")
    weekly.add_argument("--new-batch", action="store_true", help="Archive open local state when a changed CSV is present")
    weekly.add_argument("--csv", action="append", default=[], metavar="WG=PATH", help="Use an explicit CSV for a WG")

    template = sub.add_parser("score-template", help="Make the five-criterion scoring file for one WG CSV")
    template.add_argument("--wg", required=True, choices=sorted(WG_SPECS))
    template.add_argument("--csv", type=Path)
    template.add_argument("--output", type=Path)

    prepare = sub.add_parser("prepare-review", help="Validate scores and build the local review page")
    prepare.add_argument("--wg", required=True, choices=sorted(WG_SPECS))
    prepare.add_argument("--csv", type=Path)
    prepare.add_argument("--scores", type=Path)
    prepare.add_argument("--new-batch", action="store_true", help="Archive an existing different batch before starting")

    serve_parser = sub.add_parser("serve", help="Serve one prepared review page or all prepared working groups")
    serve_parser.add_argument("--wg", choices=sorted(WG_SPECS))
    serve_parser.add_argument("--all", action="store_true", help="Serve every prepared working group on one port")

    package = sub.add_parser("prepare-package", help="Stage accepted Google Doc content after every submission is reviewed")
    package.add_argument("--wg", required=True, choices=sorted(WG_SPECS))

    approve_parser = sub.add_parser("approve", help="Record one approval against an exact manifest hash")
    approve_parser.add_argument("--wg", required=True, choices=sorted(WG_SPECS))
    approve_parser.add_argument("--stage", required=True, choices=["review", "package"])
    approve_parser.add_argument("--hash", required=True)
    approve_parser.add_argument("--approved-by", required=True)
    approve_parser.add_argument("--note", default="")

    release_parser = sub.add_parser("release", help="Verify approval and print the authorized external actions")
    release_parser.add_argument("--wg", required=True, choices=sorted(WG_SPECS))
    release_parser.add_argument("--stage", required=True, choices=["review", "package"])

    record_doc_parser = sub.add_parser("record-doc", help="Record one successfully created Google Doc")
    record_doc_parser.add_argument("--wg", required=True, choices=sorted(WG_SPECS))
    record_doc_parser.add_argument("--submission-id", required=True)
    record_doc_parser.add_argument("--doc-id", required=True)
    record_doc_parser.add_argument("--doc-url", required=True)
    record_doc_parser.add_argument("--title", default="", help="Verify the created title against the manifest")

    record_message_parser = sub.add_parser("record-message", help="Record a Teams message after it is sent")
    record_message_parser.add_argument("--wg", required=True, choices=sorted(WG_SPECS))
    record_message_parser.add_argument("--stage", required=True, choices=["review", "package"])
    record_message_parser.add_argument("--message-id", required=True)

    status_parser = sub.add_parser("status", help="Show local batch and package state")
    status_parser.add_argument("--wg", choices=sorted(WG_SPECS))
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    home = args.home.expanduser()
    try:
        if args.command == "init":
            path = init_config(home, args.force)
            print(f"Config written to {path}")
            print("Built-in Drive folders and Mila's review chat are already configured. Say Review this week next.")
            return 0
        if args.command == "preflight":
            report = run_checks(config_path(home), home, SKILL_ROOT)
            if args.json:
                print_json(report)
            else:
                print_report(report)
            return 0 if report["ok"] else 2
        if args.command == "run-week":
            selected = sorted(set(args.wg or WG_SPECS))
            csv_overrides: dict[str, Path] = {}
            for value in args.csv:
                key, separator, raw_path = value.partition("=")
                if not separator or key not in WG_SPECS or not raw_path.strip():
                    raise ValueError("--csv must use WG=PATH, for example wg1=/tmp/wg1.csv.")
                csv_overrides[key] = Path(raw_path).expanduser()
            report = run_week(home, selected, args.new_batch, csv_overrides)
            print_json(report)
            return 0 if report["ok"] else 2
        if args.command == "score-template":
            csv_path = args.csv or default_csv(home, args.wg)
            submissions, _ = load_submissions(csv_path, args.wg)
            output = args.output or (wg_dir(home, args.wg) / "scores.template.json")
            write_json_atomic(output, score_template(submissions, args.wg))
            print(f"Wrote scoring template for {len(submissions)} submissions: {output}")
            print("Fill title, subtitle, five 0/1/2 scores with rationales, fit, and flags. Save as scores.json.")
            return 0
        if args.command == "prepare-review":
            csv_path = args.csv or default_csv(home, args.wg)
            scores_path = args.scores or default_scores(home, args.wg)
            manifest = prepare_review(home, args.wg, csv_path, scores_path, args.new_batch)
            print_json({
                "ok": True,
                "working_group": args.wg,
                "review_url": manifest["review_url"],
                "manifest_hash": manifest["manifest_hash"],
                "approval_prompt": manifest["approval_prompt"],
                "teams_message": manifest["teams"]["message"],
                "next": "Ask for one approval to send this Teams review alert. Do not send it before the approval is recorded.",
            })
            return 0
        if args.command == "serve":
            if not args.all and not args.wg:
                raise ValueError("Pass --wg <wg> or --all to serve prepared reviews.")
            config = require_config(home)
            review = config.get("review", {}) if isinstance(config.get("review"), dict) else {}
            targets = sorted(WG_SPECS) if args.all else [args.wg]
            apps: list[ReviewApplication] = []
            for wg in targets:
                try:
                    batch = require_batch(home, wg)
                except ValueError:
                    if args.all:
                        continue
                    raise
                apps.append(
                    ReviewApplication(
                        wg,
                        wg_dir(home, wg),
                        str(batch["review_token"]),
                        str(batch["batch_fingerprint"]),
                        batch["submissions"],
                        SKILL_ROOT / "assets" / "review.css",
                    )
                )
            if not apps:
                raise ValueError("No prepared review batches are available to serve.")
            app: ReviewApplication | ReviewHub = ReviewHub(apps) if args.all else apps[0]
            serve(app, str(review.get("host", "127.0.0.1")), int(review.get("port", 8765)))
            return 0
        if args.command == "prepare-package":
            manifest = prepare_package(home, args.wg)
            print_json({
                "ok": True,
                "working_group": args.wg,
                "manifest_hash": manifest["manifest_hash"],
                "accepted_submission_count": manifest["accepted_submission_count"],
                "documents": [
                    {"submission_id": doc["submission_id"], "doc_title": doc["doc_title"], "folder_id": doc["folder_id"]}
                    for doc in manifest["documents"]
                ],
                "teams_message": manifest["teams"]["message"],
                "approval_prompt": manifest["approval_prompt"],
                "next": "Ask for one approval of this exact package manifest. No Google Doc may be created before that approval is recorded.",
            })
            return 0
        if args.command == "approve":
            receipt = approve(home, args.wg, args.stage, args.hash, args.approved_by, args.note)
            print_json({"ok": True, "approval": receipt})
            return 0
        if args.command == "release":
            print_json(release(home, args.wg, args.stage))
            return 0
        if args.command == "record-doc":
            print_json(record_doc(home, args.wg, args.submission_id, args.doc_id, args.doc_url, args.title))
            return 0
        if args.command == "record-message":
            print_json(record_message(home, args.wg, args.stage, args.message_id))
            return 0
        if args.command == "status":
            print_json(status(home, args.wg))
            return 0
    except (ValueError, FileExistsError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    parser.error("Unknown command")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
