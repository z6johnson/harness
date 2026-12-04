#!/usr/bin/env python3
"""Deterministic CFP intake, scoring validation, and document rendering."""

from __future__ import annotations

import csv
import hashlib
import html
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from model_contract import (
    FORMATTING_PROMPT_VERSION,
    RUBRIC_VERSION,
    SCORING_PROMPT_VERSION,
    ModelContractError,
    validate_plan,
)


WG_SPECS: dict[str, dict[str, str]] = {
    "wg1": {"key": "wg1", "code": "WG1", "name": "AI and Health", "slug": "ai-and-health"},
    "wg2": {"key": "wg2", "code": "WG2", "name": "AI for Learning & Work", "slug": "ai-for-learning-and-work"},
    "wg3": {"key": "wg3", "code": "WG3", "name": "AI to Protect Humans & Humanity", "slug": "ai-to-protect-humans-and-humanity"},
    "wg4": {"key": "wg4", "code": "WG4", "name": "AI for Discovery & Innovation", "slug": "ai-for-discovery-and-innovation"},
    "wg5": {"key": "wg5", "code": "WG5", "name": "AI and the Public Good", "slug": "ai-and-the-public-good"},
}

CRITERIA: list[dict[str, str]] = [
    {
        "key": "relevance",
        "name": "Program and theme relevance",
        "description": "Fit with the working group's remit and the conference's cross-UC purpose.",
    },
    {
        "key": "approach",
        "name": "Approach or line of inquiry",
        "description": "Clarity and rigor of the methods, design, or argument.",
    },
    {
        "key": "evidence",
        "name": "Evidence and outcomes",
        "description": "Concrete results, evidence, and honest limits rather than promise alone.",
    },
    {
        "key": "replication",
        "name": "Replicability and transferability",
        "description": "Whether another UC campus or working group can learn from or reuse the work.",
    },
    {
        "key": "stakes",
        "name": "Stakes and responsible use",
        "description": "Named risks, affected people, governance, and responsible-use choices.",
    },
]

UC_EMAIL_DOMAINS = (
    "ucsd.edu",
    "ucla.edu",
    "berkeley.edu",
    "ucdavis.edu",
    "ucsf.edu",
    "uci.edu",
    "ucsb.edu",
    "ucsc.edu",
    "ucr.edu",
    "ucmerced.edu",
    "ucop.edu",
    "ucanr.edu",
    "lbl.gov",
    "llnl.gov",
    "lanl.gov",
)

EMAIL_PATTERN = re.compile(r"[A-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Z0-9-]+(?:\.[A-Z0-9-]+)+", re.IGNORECASE)
MANUAL_REVIEW_ROLE_PATTERN = re.compile(r"\b(?:student|alum(?:n(?:i|us|a|ae)?)?)\b", re.IGNORECASE)
ZERO_GAP_LABELS = {
    "relevance": "no connection to the working group",
    "approach": "no usable method or argument",
    "evidence": "assertion only, no evidence",
    "replication": "no reusable component",
    "stakes": "risks and affected people absent",
}

HEADINGS = {
    "Problem",
    "Who we are",
    "Approach",
    "What we did",
    "Evidence",
    "Evidence so far",
    "What we expect",
    "What could go wrong",
    "What did not work",
    "Replication",
    "Responsible use",
    "Impact",
    "Findings so far",
    "Format",
}


def wg_meta(wg: str) -> dict[str, str]:
    try:
        return WG_SPECS[wg]
    except KeyError as exc:
        raise ValueError(f"Unknown working group: {wg}") from exc


def clean_text(value: Any) -> str:
    text = "" if value is None else str(value)
    text = text.replace("\xa0", " ")
    text = text.replace("\u2018", "'").replace("\u2019", "'")
    text = text.replace("\u201c", '"').replace("\u201d", '"')
    text = text.replace("\u2013", "-").replace("\u2014", "-")
    text = text.replace("\u2026", "...")
    text = text.replace("\ufffd", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def one_line(value: Any) -> str:
    return re.sub(r"\s+", " ", clean_text(value)).strip()


def email_addresses(value: Any) -> list[str]:
    return [match.group(0).strip(".,;") for match in EMAIL_PATTERN.finditer(one_line(value))]


def email_domain(address: str) -> str:
    return address.rsplit("@", 1)[-1].lower().strip(".")


def is_uc_domain(domain: str) -> bool:
    normalized = domain.lower().strip(".")
    return any(normalized == suffix or normalized.endswith("." + suffix) for suffix in UC_EMAIL_DOMAINS)


def manual_review_flags(submission: dict[str, Any]) -> list[str]:
    """Return non-removable flags for eligibility checks that need a human decision."""

    flags: list[str] = []
    work_email = one_line(submission.get("email"))
    contact_email = one_line(submission.get("contact_email"))
    work_addresses = email_addresses(work_email)
    if not work_email or work_email == "Not provided" or not work_addresses:
        flags.append("Manual review: Work email is missing or not a valid address.")
    else:
        external_domains = sorted({email_domain(address) for address in work_addresses if not is_uc_domain(email_domain(address))})
        if external_domains:
            flags.append("Manual review: Work email is not from a UC domain (" + ", ".join(external_domains) + ").")

    if contact_email and contact_email != "Not provided":
        contact_addresses = email_addresses(contact_email)
        if not contact_addresses:
            flags.append("Manual review: Contact email is not a valid address.")
        else:
            external_domains = sorted(
                {email_domain(address) for address in contact_addresses if not is_uc_domain(email_domain(address))}
            )
            if external_domains:
                flags.append("Manual review: Contact email is not from a UC domain (" + ", ".join(external_domains) + ").")

    role = one_line(submission.get("role"))
    if MANUAL_REVIEW_ROLE_PATTERN.search(role):
        flags.append(f"Manual review: Role is student or alumni ({role}).")
    return flags


def zero_score_flags(scores: list[dict[str, Any]]) -> list[str]:
    """Flag any criterion scored zero so a partial profile is never read as a clean pass."""

    flags: list[str] = []
    for row in scores:
        if row.get("score") != 0:
            continue
        name = str(row.get("criterion"))
        label = ZERO_GAP_LABELS.get(str(row.get("criterion_key")), "no credit earned")
        flags.append(f"Manual review: Zero on {name} ({label}).")
    return flags


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))


def object_hash(value: Any) -> str:
    return sha256_text(canonical_json(value))


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def load_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in {path}: {exc}") from exc


def write_json_atomic(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(value, ensure_ascii=True, indent=2, sort_keys=True) + "\n"
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent), text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def write_text_atomic(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent), text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(value)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def read_csv_rows(path: Path) -> tuple[list[str], list[dict[str, str]], str]:
    raw = path.read_bytes()
    decoded: str | None = None
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            decoded = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    if decoded is None:
        raise ValueError(f"Could not decode {path} as UTF-8 or Windows-1252.")
    reader = csv.DictReader(decoded.splitlines())
    fields = list(reader.fieldnames or [])
    if not fields:
        raise ValueError(f"CSV has no header row: {path}")
    return fields, [dict(row) for row in reader], sha256_bytes(raw)


def normalized_header(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def find_column(fields: Iterable[str], *needles: str) -> str:
    normalized = [(field, normalized_header(field)) for field in fields]
    for field, header in normalized:
        if all(needle.lower() in header for needle in needles):
            return field
    raise ValueError("No CSV column matched: " + " / ".join(needles))


def format_submitted(value: str) -> str:
    text = one_line(value)
    if not text:
        return "Not provided"
    for fmt in ("%m/%d/%Y %H:%M", "%m/%d/%Y %H:%M:%S", "%m/%d/%y %H:%M", "%m/%d/%y %H:%M:%S"):
        try:
            dt = datetime.strptime(text, fmt)
        except ValueError:
            continue
        hour = dt.hour % 12 or 12
        suffix = "AM" if dt.hour < 12 else "PM"
        return f"{dt.strftime('%b')} {dt.day}, {dt.year}, {hour}:{dt.minute:02d} {suffix}"
    return text


def theme_labels(value: Any) -> list[str]:
    labels: list[str] = []
    for part in clean_text(value).split(";"):
        label = one_line(part.split(":", 1)[0])
        if label and label not in labels:
            labels.append(label)
    return labels


def split_sections(text: str) -> list[dict[str, Any]]:
    sections: list[dict[str, Any]] = []
    current: dict[str, Any] = {"heading": "", "paras": []}
    buffer: list[str] = []

    def flush_para() -> None:
        nonlocal buffer
        if buffer:
            current["paras"].append(" ".join(part.strip() for part in buffer if part.strip()))
            buffer = []

    for raw_line in clean_text(text).splitlines():
        line = raw_line.strip()
        if not line:
            flush_para()
            continue
        inline = re.match(r"^([A-Z][A-Za-z ]{2,40}):\s*(.+)$", line)
        heading = ""
        if line in HEADINGS:
            heading = line
        elif inline and inline.group(1).strip() in HEADINGS:
            heading = inline.group(1).strip()
        if heading:
            flush_para()
            if current["heading"] or current["paras"]:
                sections.append(current)
            current = {"heading": heading, "paras": []}
            if inline and line not in HEADINGS:
                current["paras"].append(inline.group(2).strip())
        else:
            buffer.append(line)

    flush_para()
    if current["heading"] or current["paras"]:
        sections.append(current)
    return sections


def render_sections(text: str, heading_tag: str = "h3") -> str:
    chunks: list[str] = []
    for section in split_sections(text):
        heading = str(section["heading"])
        if heading:
            chunks.append(f"<{heading_tag}>{html.escape(heading)}</{heading_tag}>")
        for para in section["paras"]:
            chunks.append(f"<p>{html.escape(str(para))}</p>")
    if not chunks and clean_text(text):
        chunks.append(f"<p>{html.escape(clean_text(text))}</p>")
    return "\n".join(chunks)


def load_submissions(csv_path: Path, wg: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    meta = wg_meta(wg)
    fields, rows, csv_hash = read_csv_rows(csv_path)
    columns = {
        "id": find_column(fields, "id"),
        "completion": find_column(fields, "completion time"),
        "campus": find_column(fields, "campus"),
        "role": find_column(fields, "role"),
        "discipline": find_column(fields, "discipline"),
        "name": find_column(fields, "proposal submission", "full name"),
        "email": find_column(fields, "work email"),
        "experience": find_column(fields, "current experience with ai"),
        "change": find_column(fields, "most significant way"),
        "impact": find_column(fields, "how is ai impacting"),
        "support": find_column(fields, "what support"),
        "themes": find_column(fields, "which theme"),
        "proposal": find_column(fields, "share your proposal"),
    }
    try:
        contact_email_column = find_column(fields, "contact email")
    except ValueError:
        contact_email_column = ""

    submissions: list[dict[str, Any]] = []
    excluded: list[dict[str, str]] = []
    seen: set[str] = set()
    for row_number, row in enumerate(rows, start=2):
        submission_id = one_line(row.get(columns["id"], ""))
        name = one_line(row.get(columns["name"], ""))
        proposal = clean_text(row.get(columns["proposal"], ""))
        if not name and not proposal:
            continue
        if not submission_id:
            excluded.append({"row": str(row_number), "id": "", "reason": "no submission ID"})
            continue
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,100}", submission_id):
            excluded.append({"row": str(row_number), "id": submission_id, "reason": "invalid submission ID"})
            continue
        if not name:
            excluded.append({"row": str(row_number), "id": submission_id, "reason": "submitter name missing"})
            continue
        if not proposal:
            excluded.append({"row": str(row_number), "id": submission_id, "reason": "proposal text missing"})
            continue
        if submission_id in seen:
            excluded.append({"row": str(row_number), "id": submission_id, "reason": "duplicate submission ID"})
            continue
        seen.add(submission_id)
        submissions.append(
            {
                "id": submission_id,
                "wg": wg,
                "wg_code": meta["code"],
                "wg_name": meta["name"],
                "name": name,
                "campus": one_line(row.get(columns["campus"], "")) or "Not provided",
                "role": one_line(row.get(columns["role"], "")) or "Not provided",
                "discipline": one_line(row.get(columns["discipline"], "")) or "Not provided",
                "email": one_line(row.get(columns["email"], "")) or "Not provided",
                "contact_email": one_line(row.get(contact_email_column, "")) if contact_email_column else "Not provided",
                "submitted": format_submitted(row.get(columns["completion"], "")),
                "experience": one_line(row.get(columns["experience"], "")) or "Not provided",
                "change": one_line(row.get(columns["change"], "")) or "Not provided",
                "impact": one_line(row.get(columns["impact"], "")) or "Not provided",
                "support": one_line(row.get(columns["support"], "")) or "Not provided",
                "themes": theme_labels(row.get(columns["themes"], "")),
                "proposal": proposal,
            }
        )
    if not submissions:
        detail = "; ".join(f"row {item['row']}: {item['reason']}" for item in excluded) or "no data rows"
        raise ValueError(f"No complete submissions were found in the CSV ({detail}).")
    return submissions, {
        "csv_sha256": csv_hash,
        "csv_name": csv_path.name,
        "row_count": len(submissions),
        "excluded": excluded,
    }


def score_template(submissions: list[dict[str, Any]], wg: str) -> dict[str, Any]:
    meta = wg_meta(wg)
    return {
        "schema_version": 1,
        "_meta": {
            "model_plan": None,
            "model_plan_hash": "",
            "rubric_version": RUBRIC_VERSION,
            "prompt_versions": {
                "scoring": SCORING_PROMPT_VERSION,
                "formatting": FORMATTING_PROMPT_VERSION,
            },
        },
        "working_group": meta["code"],
        "working_group_name": meta["name"],
        "rubric": {
            "scale": {"0": "Does not meet", "1": "Partially meets", "2": "Clearly meets"},
            "criteria": CRITERIA,
            "decision_rule": "Total >= 5 is AI Accept; total < 5 is AI Reject.",
        },
        "submissions": [
            {
                "id": submission["id"],
                "submitter": submission["name"],
                "campus": submission["campus"],
                "themes": submission["themes"],
                "proposal": submission["proposal"],
                "title": "",
                "subtitle": "",
                "scores": [
                    {"criterion": criterion["name"], "score": None, "rationale": ""}
                    for criterion in CRITERIA
                ],
                "fit": "",
                "flags": manual_review_flags(submission),
            }
            for submission in submissions
        ],
    }


def score_meta(raw_scores: Any) -> dict[str, Any]:
    """Return the validated model plan recorded with a scoring record."""

    if not isinstance(raw_scores, dict):
        raise ValueError("Score file must contain an object.")
    meta = raw_scores.get("_meta")
    if not isinstance(meta, dict):
        raise ValueError(
            "The scoring record has no _meta model plan. Resolve the scoring and formatting model types "
            "through the bundled model contract before scoring."
        )
    plan = meta.get("model_plan")
    if not isinstance(plan, dict):
        raise ValueError(
            "The scoring record has no model_plan. Record the resolved model plan before scoring so "
            "every user scores with the same model types."
        )
    try:
        validated = validate_plan(plan)
    except ModelContractError as exc:
        raise ValueError(str(exc)) from exc
    if meta.get("model_plan_hash") not in {"", None, validated["plan_hash"]}:
        raise ValueError("The recorded model plan hash does not match the recorded model plan.")
    if meta.get("rubric_version") not in {None, RUBRIC_VERSION}:
        raise ValueError("The scoring record uses a different rubric version.")
    return validated


def _score_map(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict) and isinstance(raw.get("submissions"), list):
        result: dict[str, Any] = {}
        for entry in raw["submissions"]:
            if not isinstance(entry, dict):
                raise ValueError("Every scored submission must be an object.")
            submission_id = one_line(entry.get("id"))
            if not submission_id:
                raise ValueError("Every scored submission needs an id.")
            if submission_id in result:
                raise ValueError(f"Duplicate score entry for {submission_id}.")
            result[submission_id] = entry
        return result
    if isinstance(raw, dict):
        return {str(key): value for key, value in raw.items() if not str(key).startswith("_")}
    raise ValueError("Score file must contain an object keyed by submission ID, or a submissions list.")


def validate_scores(
    submissions: list[dict[str, Any]],
    raw_scores: Any,
    expected_plan: dict[str, Any] | None = None,
) -> dict[str, dict[str, Any]]:
    plan = score_meta(raw_scores)
    if expected_plan is not None and plan["plan_hash"] != expected_plan.get("plan_hash"):
        raise ValueError(
            "The scoring record was produced with a different model plan. "
            "Do not mix model types inside one batch; start a deliberate new batch or re-score."
        )
    score_map = _score_map(raw_scores)
    expected = {submission["id"] for submission in submissions}
    missing = sorted(expected - set(score_map))
    if missing:
        raise ValueError("Scores are missing for: " + ", ".join(missing))
    extra = sorted(set(score_map) - expected)
    if extra:
        raise ValueError("Score file contains submissions not in this WG CSV: " + ", ".join(extra))

    normalized: dict[str, dict[str, Any]] = {}
    for submission in submissions:
        submission_id = str(submission["id"])
        entry = score_map[submission_id]
        if not isinstance(entry, dict):
            raise ValueError(f"Score entry {submission_id} must be an object.")
        title = one_line(entry.get("title"))
        subtitle = one_line(entry.get("subtitle"))
        fit = one_line(entry.get("fit"))
        flags_raw = entry.get("flags", [])
        if not title:
            raise ValueError(f"Score entry {submission_id} needs a title.")
        if len(title) > 140:
            raise ValueError(f"Title for {submission_id} must be 140 characters or fewer.")
        if not subtitle:
            raise ValueError(f"Score entry {submission_id} needs a subtitle.")
        if not fit:
            raise ValueError(f"Score entry {submission_id} needs a fit summary.")
        if not isinstance(flags_raw, list):
            raise ValueError(f"Flags for {submission_id} must be a list.")
        flags = [one_line(flag) for flag in flags_raw if one_line(flag)]
        score_rows = entry.get("scores")
        if not isinstance(score_rows, list) or len(score_rows) != len(CRITERIA):
            raise ValueError(f"Score entry {submission_id} needs exactly {len(CRITERIA)} criterion scores.")
        clean_scores: list[dict[str, Any]] = []
        for index, criterion in enumerate(CRITERIA):
            row = score_rows[index]
            if not isinstance(row, dict):
                raise ValueError(f"Score {submission_id}/{criterion['name']} must be an object.")
            value = row.get("score")
            if isinstance(value, bool) or not isinstance(value, int) or value not in {0, 1, 2}:
                raise ValueError(f"Score {submission_id}/{criterion['name']} must be 0, 1, or 2.")
            rationale = one_line(row.get("rationale"))
            if len(rationale) < 12:
                raise ValueError(f"Score {submission_id}/{criterion['name']} needs a substantive rationale.")
            clean_scores.append(
                {"criterion": criterion["name"], "criterion_key": criterion["key"], "score": value, "rationale": rationale}
            )
        known_flags = {flag.casefold() for flag in flags}
        for required_flag in [*manual_review_flags(submission), *zero_score_flags(clean_scores)]:
            if required_flag.casefold() not in known_flags:
                flags.append(required_flag)
                known_flags.add(required_flag.casefold())
        total = sum(row["score"] for row in clean_scores)
        normalized[submission_id] = {
            "title": title,
            "subtitle": subtitle,
            "scores": clean_scores,
            "total": total,
            "ai": "accept" if total >= 5 else "reject",
            "fit": fit,
            "flags": flags,
        }
    return normalized


def apply_scores(
    submissions: list[dict[str, Any]],
    scores: dict[str, dict[str, Any]],
    wg: str,
    model_plan: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for submission in submissions:
        item = dict(submission)
        score = scores[str(submission["id"])]
        item.update(score)
        if model_plan is not None:
            item["model_plan"] = model_plan
        item["doc_title"] = document_title(wg, item)
        result.append(item)
    return result


def document_title(wg: str, submission: dict[str, Any]) -> str:
    meta = wg_meta(wg)
    parts = [
        meta["code"],
        meta["name"],
        str(submission["id"]),
        str(submission["name"]),
        str(submission["title"]),
    ]
    title = " - ".join(part.strip() for part in parts if part)
    title = re.sub(r"[\\/:*?\"<>|]+", "-", title)
    title = re.sub(r"\s+", " ", title).strip(" .")
    return title[:220].rstrip(" .-")


def validation_label(decision: str, ai: str) -> str:
    decision_label = "Accept" if decision == "accept" else "Reject"
    agreement = "Agrees with AI" if decision == ai else "Overrides AI"
    return f"{agreement}: {decision_label}"


def review_record_complete(record: Any) -> bool:
    return isinstance(record, dict) and record.get("decision") in {"accept", "reject"}


def accepted_submissions(submissions: list[dict[str, Any]], decisions: dict[str, Any]) -> list[dict[str, Any]]:
    return [submission for submission in submissions if decisions.get(str(submission["id"]), {}).get("decision") == "accept"]


def review_progress(submissions: list[dict[str, Any]], decisions: dict[str, Any]) -> dict[str, int]:
    total = len(submissions)
    reviewed = sum(1 for submission in submissions if review_record_complete(decisions.get(str(submission["id"]))))
    accepted = sum(1 for submission in submissions if decisions.get(str(submission["id"]), {}).get("decision") == "accept")
    ai_accept = sum(1 for submission in submissions if submission["ai"] == "accept")
    return {"total": total, "reviewed": reviewed, "awaiting": total - reviewed, "accepted": accepted, "ai_accept": ai_accept}


def render_doc(submission: dict[str, Any], record: dict[str, Any], wg: str) -> str:
    meta = wg_meta(wg)
    plan = submission.get("model_plan") if isinstance(submission.get("model_plan"), dict) else {}
    roles = plan.get("roles", {}) if isinstance(plan.get("roles"), dict) else {}
    scoring_role = roles.get("scoring", {}) if isinstance(roles.get("scoring"), dict) else {}
    formatting_role = roles.get("formatting", {}) if isinstance(roles.get("formatting"), dict) else {}
    model_note = ""
    if scoring_role and formatting_role:
        model_note = (
            f"<p><strong>Scoring model:</strong> {html.escape(str(scoring_role.get('model_type', '')))}"
            f" ({html.escape(str(scoring_role.get('model', '')))})<br>"
            f"<strong>Formatting model:</strong> {html.escape(str(formatting_role.get('model_type', '')))}"
            f" ({html.escape(str(formatting_role.get('model', '')))})<br>"
            f"<strong>Model plan:</strong> {html.escape(str(plan.get('plan_hash', '')))}</p>"
        )
    themes = ", ".join(str(theme) for theme in submission["themes"]) or "Not provided"
    score_rows = "".join(
        f"""
        <tr>
          <td>{html.escape(str(item['criterion']))}</td>
          <td class="score">{int(item['score'])} / 2</td>
          <td>{html.escape(str(item['rationale']))}</td>
        </tr>"""
        for item in submission["scores"]
    )
    flags = "".join(f"<li>{html.escape(str(flag))}</li>" for flag in submission["flags"]) or "<li>None recorded.</li>"
    decision = str(record.get("decision", ""))
    note = str(record.get("note", "")).strip()
    reviewed_at = str(record.get("reviewed_at", "")).strip()
    reviewed_display = reviewed_at
    if reviewed_at:
        try:
            reviewed_display = datetime.fromisoformat(reviewed_at.replace("Z", "+00:00")).strftime(
                "%B %d, %Y at %I:%M %p UTC"
            )
        except ValueError:
            pass

    return f"""<!doctype html>
<html lang="en-US">
<head>
  <meta charset="utf-8">
  <title>{html.escape(str(submission['doc_title']))}</title>
  <style>
    body {{ color: #182b49; font-family: Arial, Helvetica, sans-serif; font-size: 11pt; line-height: 1.5; }}
    h1 {{ color: #00629b; font-size: 22pt; margin: 0 0 4pt; }}
    h2 {{ color: #182b49; font-size: 14pt; margin: 22pt 0 8pt; border-bottom: 1px solid #d8d7d7; padding-bottom: 4pt; }}
    h3 {{ color: #182b49; font-size: 11pt; margin: 14pt 0 4pt; }}
    p {{ margin: 0 0 9pt; }}
    table {{ border-collapse: collapse; width: 100%; }}
    .meta td {{ padding: 3pt 12pt 3pt 0; vertical-align: top; }}
    .label {{ color: #5f6b79; font-size: 9pt; text-transform: uppercase; }}
    .triage {{ background: #f2f5f7; border-left: 4px solid #00629b; padding: 12pt 14pt; }}
    .triage p {{ margin: 0 0 5pt; }}
    th, td {{ border-bottom: 1px solid #d8d7d7; padding: 7pt 8pt; text-align: left; vertical-align: top; }}
    th {{ background: #f2f5f7; font-size: 9pt; text-transform: uppercase; }}
    .score {{ font-family: monospace; white-space: nowrap; font-weight: bold; }}
    .note {{ background: #fffaf0; border-left: 4px solid #c99a2e; padding: 10pt 12pt; }}
  </style>
</head>
<body>
  <h1>{html.escape(meta['code'] + '. ' + meta['name'])}</h1>
  <p><strong>{html.escape(str(submission['title']))}</strong><br>{html.escape(str(submission['subtitle']))}</p>

  <table class="meta">
    <tr><td class="label">Submission</td><td>{html.escape(str(submission['id']))}</td></tr>
    <tr><td class="label">Submitter</td><td>{html.escape(str(submission['name']))}</td></tr>
    <tr><td class="label">Campus</td><td>{html.escape(str(submission['campus']))}</td></tr>
    <tr><td class="label">Role</td><td>{html.escape(str(submission['role']))}</td></tr>
    <tr><td class="label">Discipline</td><td>{html.escape(str(submission['discipline']))}</td></tr>
    <tr><td class="label">Work email</td><td>{html.escape(str(submission['email']))}</td></tr>
    <tr><td class="label">Contact email</td><td>{html.escape(str(submission.get('contact_email', 'Not provided')))}</td></tr>
    <tr><td class="label">Submitted</td><td>{html.escape(str(submission['submitted']))}</td></tr>
    <tr><td class="label">Themes</td><td>{html.escape(themes)}</td></tr>
  </table>

  <h2>AI triage and review</h2>
  <div class="triage">
    <p><strong>AI score:</strong> {int(submission['total'])} / 10</p>
    <p><strong>AI recommendation:</strong> {'Accept' if submission['ai'] == 'accept' else 'Reject'}</p>
    <p><strong>Review decision:</strong> {'Accept' if decision == 'accept' else 'Reject'}</p>
    <p><strong>Validation:</strong> {html.escape(validation_label(decision, str(submission['ai'])))}</p>
    <p><strong>Reviewed:</strong> {html.escape(reviewed_display or 'Not recorded')}</p>
    {model_note}
  </div>
  <p><strong>Fit summary.</strong> {html.escape(str(submission['fit']))}</p>
  <p><strong>Review flags.</strong></p>
  <ul>{flags}</ul>
  {f'<div class="note"><strong>Review note.</strong><br>{html.escape(note)}</div>' if note else ''}

  <h2>Scoring</h2>
  <p>Five criteria, scored 0-2 each. A total of 5 or higher is an AI Accept; below 5 is an AI Reject.</p>
  <table>
    <thead><tr><th>Criterion</th><th>Score</th><th>Rationale</th></tr></thead>
    <tbody>{score_rows}
    </tbody>
  </table>

  <h2>Proposal</h2>
  {render_sections(str(submission['proposal']))}

  <h2>Submitter context</h2>
  <h3>Current experience with AI</h3>
  <p>{html.escape(str(submission['experience']))}</p>
  <h3>Most significant change</h3>
  <p>{html.escape(str(submission['change']))}</p>
  <h3>Impact</h3>
  <p>{html.escape(str(submission['impact']))}</p>
  <h3>Support requested</h3>
  <p>{html.escape(str(submission['support']))}</p>
</body>
</html>
"""
