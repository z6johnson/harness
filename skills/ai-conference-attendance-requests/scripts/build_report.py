#!/usr/bin/env python3
"""Build one Markdown conference-request summary per UC AI conference event."""

from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterable, Mapping, Sequence
from zoneinfo import ZoneInfo


PT = ZoneInfo("America/Los_Angeles")
STATUS_LABELS = {
    "open": "Open - next steps not confirmed",
    "confirmed": "Confirmed",
    "declined": "Declined",
    "referred": "Referred elsewhere",
}
REQUEST_TYPE_LABELS = {
    "attendance": "Attendance",
    "participation": "Participation",
    "speaker": "Speaker or talk",
    "contributor": "Contributor",
}
REQUIRED_REQUEST_FIELDS = {
    "event_id",
    "request_type",
    "requester_name",
    "affiliation",
    "email",
    "request_text",
    "received_utc",
    "thread_subject",
    "source_message_id",
    "status",
}


@dataclass(frozen=True)
class Event:
    event_id: str
    event_name: str
    working_group: str
    date_display: str
    schedule: str
    venue: str
    cohosts: str
    aliases: str
    date_source: str

    @property
    def filename(self) -> str:
        return f"{self.event_id}.md"


@dataclass(frozen=True)
class Request:
    row: Mapping[str, str]
    event: Event
    received: datetime


@dataclass(frozen=True)
class Exclusion:
    row: Mapping[str, str]
    received: datetime | None


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def parse_pt(value: str, field: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field} must be ISO 8601: {value!r}") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=PT)
    return parsed.astimezone(PT)


def format_datetime(value: datetime) -> str:
    hour = value.strftime("%I").lstrip("0") or "0"
    return f"{value.strftime('%B')} {value.day}, {value.year} at {hour}:{value.strftime('%M %p %Z')}"


def format_date(value: datetime) -> str:
    return f"{value.strftime('%B')} {value.day}, {value.year}"


def format_window(start: datetime, end: datetime) -> str:
    if start.date() == end.date():
        return format_date(start)
    if start.year == end.year:
        return f"{start.strftime('%B')} {start.day}-{end.day}, {end.year}"
    return f"{format_date(start)} through {format_date(end)}"


def load_events(path: Path) -> list[Event]:
    events = [Event(**{key: (value or "").strip() for key, value in row.items()}) for row in read_csv(path)]
    if not events:
        raise ValueError("event registry is empty")
    ids = [event.event_id for event in events]
    if len(ids) != len(set(ids)):
        raise ValueError("event registry contains duplicate event_id values")
    return events


def load_requests(rows: Iterable[Mapping[str, str]], events: Sequence[Event], start: datetime, end: datetime) -> list[Request]:
    by_id = {event.event_id: event for event in events}
    requests: list[Request] = []
    seen_sources: set[str] = set()
    for row_number, row in enumerate(rows, start=2):
        missing = sorted(field for field in REQUIRED_REQUEST_FIELDS if not (row.get(field) or "").strip())
        if missing:
            raise ValueError(f"requests row {row_number} is missing: {', '.join(missing)}")
        event_id = row["event_id"].strip()
        if event_id not in by_id:
            raise ValueError(f"requests row {row_number} has unknown event_id: {event_id}")
        received = parse_pt(row["received_utc"], f"requests row {row_number} received_utc")
        if received < start or received > end:
            raise ValueError(
                f"requests row {row_number} is outside the report window: {received.isoformat()}"
            )
        status = row["status"].strip().lower()
        if status not in STATUS_LABELS:
            raise ValueError(f"requests row {row_number} has unknown status: {status}")
        request_type = row["request_type"].strip().lower()
        if request_type not in REQUEST_TYPE_LABELS:
            raise ValueError(f"requests row {row_number} has unknown request_type: {request_type}")
        source_id = row["source_message_id"].strip()
        if source_id in seen_sources:
            raise ValueError(f"requests row {row_number} repeats source_message_id: {source_id}")
        seen_sources.add(source_id)
        requests.append(Request(row=row, event=by_id[event_id], received=received))
    return sorted(requests, key=lambda item: (item.received, item.row["requester_name"]))


def load_exclusions(rows: Iterable[Mapping[str, str]]) -> list[Exclusion]:
    parsed: list[Exclusion] = []
    for row_number, raw in enumerate(rows, start=2):
        row = {key: (value or "").strip() for key, value in raw.items()}
        received = None
        if row.get("received_utc"):
            received = parse_pt(row["received_utc"], f"exclusions row {row_number} received_utc")
        parsed.append(Exclusion(row=row, received=received))
    return sorted(parsed, key=lambda item: (item.received is None, item.received or datetime.min.replace(tzinfo=PT)))


def md_cell(value: str) -> str:
    return re.sub(r"\s+", " ", value.replace("|", "\\|")).strip()


def type_breakdown(requests: Sequence[Request]) -> str:
    counts = Counter(request.row["request_type"].strip().lower() for request in requests)
    order = [name for name in REQUEST_TYPE_LABELS if counts.get(name)]
    return ", ".join(f"{counts[name]} {name}" for name in order)


def status_summary(requests: Sequence[Request]) -> str:
    counts = Counter(request.row["status"].strip().lower() for request in requests)
    if not requests:
        return "No conference requests or participation interest found."
    pieces = [f"{len(requests)} request{'s' if len(requests) != 1 else ''} ({type_breakdown(requests)})"]
    if counts.get("open"):
        pieces.append(f"{counts['open']} open")
    if counts.get("confirmed"):
        pieces.append(f"{counts['confirmed']} confirmed")
    for status in ("declined", "referred"):
        if counts.get(status):
            pieces.append(f"{counts[status]} {status}")
    return "; ".join(pieces) + "."


def event_header(event: Event, start: datetime, end: datetime, prepared: datetime, mailbox: str) -> list[str]:
    return [
        f"# {event.event_name}: Conference Requests",
        "",
        f"**Event:** {event.event_name}",
        f"**Working group:** {event.working_group}",
        f"**Date:** {event.date_display}",
        f"**Schedule:** {event.schedule}",
        f"**Venue:** {event.venue}",
        f"**Campus co-hosts:** {event.cohosts}",
        f"**Report window:** {format_window(start, end)} PT",
        f"**Prepared:** {format_datetime(prepared)}",
        f"**Mailbox reviewed:** {mailbox}",
        "",
        "> Mailbox note: this is the connected account's mailbox and may contain shared ai@ucop.edu traffic. It is not evidence of delegated access to the ai@ucop.edu mailbox.",
        "",
    ]


def render_event(
    event: Event,
    requests: Sequence[Request],
    exclusions: Sequence[Exclusion],
    start: datetime,
    end: datetime,
    prepared: datetime,
    mailbox: str,
) -> str:
    lines = event_header(event, start, end, prepared, mailbox)
    lines.extend(["## Summary", "", status_summary(requests), ""])
    if not requests:
        lines.extend(
            [
                "No message in the report window asked to attend, participate in, speak at, or contribute to this event.",
                "Conference promotion, invitee recommendations, logistics, and working-group administration are excluded.",
                "",
            ]
        )
    else:
        lines.extend(["## Requests", ""])
        for index, request in enumerate(requests, start=1):
            row = request.row
            status = STATUS_LABELS[row["status"].strip().lower()]
            title = row.get("requester_title", "").strip()
            lines.extend(
                [
                    f"### {index}. {row['requester_name'].strip()}",
                    "",
                    f"- **Role:** {title or 'Not stated'}",
                    f"- **Affiliation:** {row['affiliation'].strip()}",
                    f"- **Email:** {row['email'].strip()}",
                    f"- **Request type:** {REQUEST_TYPE_LABELS[row['request_type'].strip().lower()]}",
                    f"- **Received:** {format_datetime(request.received)}",
                    f"- **Status:** {status}",
                    f"- **Request:** {row['request_text'].strip()}",
                    f"- **Thread:** {row['thread_subject'].strip()}",
                    f"- **Source message ID:** `{row['source_message_id'].strip()}`",
                ]
            )
            response_text = row.get("response_text", "").strip()
            if response_text:
                response_time = parse_pt(row["response_utc"], "response_utc") if row.get("response_utc", "").strip() else None
                response_prefix = f"**Follow-up ({format_datetime(response_time)}):** " if response_time else "**Follow-up:** "
                lines.append(f"- {response_prefix}{response_text}")
                if row.get("response_message_id", "").strip():
                    lines.append(f"- **Follow-up source:** `{row['response_message_id'].strip()}`")
            notes = row.get("notes", "").strip()
            if notes:
                lines.append(f"- **Audit note:** {notes}")
            lines.append("")

    if exclusions:
        lines.extend(["## Reviewed But Excluded", "", "| Date | Thread | Category | Reason |", "|---|---|---|---|"])
        for item in exclusions:
            row = item.row
            date_text = format_date(item.received) if item.received else "Not dated"
            lines.append(
                "| {date} | {subject} | {category} | {reason} |".format(
                    date=md_cell(date_text),
                    subject=md_cell(row.get("thread_subject", "")),
                    category=md_cell(row.get("category", "")),
                    reason=md_cell(row.get("reason", "")),
                )
            )
        lines.append("")

    lines.extend(
        [
            "## Decision Rule",
            "",
            "A request is an ask to attend, participate, speak, or contribute, or a question about how to take the next step for this conference. Recommendations for invitees, CFP outreach with no personal ask, logistics, and working-group membership stay excluded.",
            "",
        ]
    )
    return "\n".join(lines)


def render_index(
    events: Sequence[Event],
    requests: Sequence[Request],
    exclusions: Sequence[Exclusion],
    start: datetime,
    end: datetime,
    prepared: datetime,
    mailbox: str,
    coverage_note: str = "",
) -> str:
    by_event: dict[str, list[Request]] = defaultdict(list)
    for request in requests:
        by_event[request.event.event_id].append(request)
    excluded_by_event = Counter(item.row.get("event_id", "") for item in exclusions)
    known_ids = {event.event_id for event in events}
    other_exclusions = sum(count for event_id, count in excluded_by_event.items() if event_id not in known_ids)
    confirmed = sum(1 for request in requests if request.row["status"].strip().lower() == "confirmed")
    open_count = sum(1 for request in requests if request.row["status"].strip().lower() == "open")

    lines = [
        "# UC AI Conference Series: Weekly Conference Requests",
        "",
        f"**Report week:** {format_window(start, end)} PT  ",
        f"**Prepared:** {format_datetime(prepared)}  ",
        f"**Mailbox reviewed:** {mailbox}  ",
        "**Scope:** Requests to attend, participate in, speak at, or contribute to the five 2027 UC AI Conference Series events.  ",
        f"**Result:** {len(requests)} request{'s' if len(requests) != 1 else ''} across {len(events)} events ({type_breakdown(requests) or 'none'}); {open_count} open; {confirmed} confirmed.",
        "",
        "> Mailbox note: this is the connected account's mailbox and may contain shared ai@ucop.edu traffic. It is not evidence of delegated access to the ai@ucop.edu mailbox.",
        "",
    ]
    if coverage_note.strip():
        lines.extend(["## Coverage And Limits", "", coverage_note.strip(), ""])
    lines.extend(
        [
        "## Send Copy",
        "",
        "A compact message for working group leads is in [email-ready.md](email-ready.md).",
        "",
        ]
    )
    for event in events:
        event_requests = by_event.get(event.event_id, [])
        if event_requests:
            names = ", ".join(item.row["requester_name"].strip() for item in event_requests)
            lines.append(
                f"- **{event.event_name}:** {len(event_requests)} request"
                f"{'s' if len(event_requests) != 1 else ''} ({type_breakdown(event_requests)}) - {names}."
            )
        else:
            lines.append(f"- **{event.event_name}:** No requests found.")
    if open_count:
        lines.extend(["", f"Follow-up needed: {open_count} request{'s' if open_count != 1 else ''} still open."])
    lines.append("")

    lines.extend(
        [
            "## At A Glance",
            "",
            "| Event | Conference | Requests | Types | Open | Confirmed | Excluded threads |",
            "|---|---|---:|---|---:|---:|---:|",
        ]
    )
    for event in events:
        event_requests = by_event.get(event.event_id, [])
        event_open = sum(1 for item in event_requests if item.row["status"].strip().lower() == "open")
        event_confirmed = sum(1 for item in event_requests if item.row["status"].strip().lower() == "confirmed")
        lines.append(
            f"| [{md_cell(event.event_name)}]({event.filename}) | {md_cell(event.date_display)} | "
            f"{len(event_requests)} | {md_cell(type_breakdown(event_requests)) or '-'} | {event_open} | "
            f"{event_confirmed} | {excluded_by_event.get(event.event_id, 0)} |"
        )
    if other_exclusions:
        lines.extend(["", f"Other reviewed out-of-scope threads: {other_exclusions}."])

    lines.extend(
        [
            "",
            "## Event Reports",
            "",
        ]
    )
    for event in events:
        lines.append(f"- [{event.event_name}]({event.filename}) - {event.date_display}")

    lines.extend(
        [
            "",
            "## Method",
            "",
            "1. Enumerated the window rather than trusting search ranking: received-time slices in the connected mailbox, and every message in a forwarded weekly bundle when the shared mailbox is not delegated.",
            "2. Swept the request lexicon for attendance, participation, speaker, and contributor phrasing over decoded full bodies, then read each candidate.",
            "3. Retained personal asks, de-duplicated forwards and replies, and labelled each with a request type.",
            "4. Excluded invitee recommendations, CFP outreach with no personal ask, logistics, membership, governance, and unrelated events.",
            "5. Required a source message ID and kept all dates in Pacific time.",
            "",
            "## Decision Rule",
            "",
            "A message counts when someone asks to attend, asks to participate, proposes or asks to give a talk, or offers to contribute to the program. An invitation-list recommendation is not a request. A promise to encourage someone else to submit is not that person's request.",
            "",
        ]
    )
    return "\n".join(lines)


def render_email(
    events: Sequence[Event],
    requests: Sequence[Request],
    start: datetime,
    end: datetime,
    mailbox: str,
    coverage_summary: str = "",
) -> str:
    by_event: dict[str, list[Request]] = defaultdict(list)
    for request in requests:
        by_event[request.event.event_id].append(request)

    lines = [
        f"Subject: UC AI Conference Series requests - week of {format_window(start, end)}",
        "",
        "Hello,",
        "",
        f"Here is the weekly review of requests for the UC AI Conference Series for {format_window(start, end)}. The review covers all five events and separates personal interest (attendance, participation, speaking, contributing) from CFP outreach, invitee recommendations, logistics, and working-group administration.",
        "",
    ]
    for event in events:
        event_requests = by_event.get(event.event_id, [])
        lines.append(f"{event.event_name} ({event.date_display})")
        if not event_requests:
            lines.append("- No requests found.")
        else:
            for request in event_requests:
                row = request.row
                status = STATUS_LABELS[row["status"].strip().lower()]
                request_type = REQUEST_TYPE_LABELS[row["request_type"].strip().lower()]
                lines.append(
                    f"- {row['requester_name'].strip()}, {row['affiliation'].strip()} - {request_type} - {status}."
                )
        lines.append("")

    open_count = sum(1 for request in requests if request.row["status"].strip().lower() == "open")
    if open_count:
        verb = "remains" if open_count == 1 else "remain"
        lines.extend([f"Follow-up needed: {open_count} request{'s' if open_count != 1 else ''} {verb} open.", ""])
    lines.extend(
        [
            "The detailed event summaries include source message IDs, contact details, follow-up notes, and the threads reviewed but excluded.",
            "",
            "Please review and advise on any next step.",
            "",
            f"Mailbox reviewed: {mailbox}. This is the connected account's mailbox and may contain shared ai@ucop.edu traffic; it is not a delegated ai@ucop.edu mailbox.",
            "",
        ]
    )
    if coverage_summary.strip():
        lines.extend([f"Coverage note: {coverage_summary.strip()}", ""])
    return "\n".join(lines)


def build_report(
    registry_path: Path,
    requests_path: Path,
    exclusions_path: Path,
    output_dir: Path,
    window_start: str,
    window_end: str,
    prepared_at: str,
    mailbox: str,
    coverage_note: str = "",
    coverage_summary: str = "",
) -> list[Path]:
    start = parse_pt(window_start, "window_start")
    end = parse_pt(window_end, "window_end")
    prepared = parse_pt(prepared_at, "prepared_at")
    if end < start:
        raise ValueError("window_end must not be earlier than window_start")

    events = load_events(registry_path)
    requests = load_requests(read_csv(requests_path), events, start, end)
    exclusions = load_exclusions(read_csv(exclusions_path))

    by_event: dict[str, list[Request]] = defaultdict(list)
    for request in requests:
        by_event[request.event.event_id].append(request)
    excluded_by_event: dict[str, list[Exclusion]] = defaultdict(list)
    for item in exclusions:
        excluded_by_event[item.row.get("event_id", "")].append(item)

    output_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for event in events:
        path = output_dir / event.filename
        path.write_text(
            render_event(
                event,
                by_event.get(event.event_id, []),
                excluded_by_event.get(event.event_id, []),
                start,
                end,
                prepared,
                mailbox,
            ),
            encoding="utf-8",
        )
        written.append(path)

    index_path = output_dir / "README.md"
    index_path.write_text(
        render_index(events, requests, exclusions, start, end, prepared, mailbox, coverage_note),
        encoding="utf-8",
    )
    email_path = output_dir / "email-ready.md"
    email_path.write_text(
        render_email(events, requests, start, end, mailbox, coverage_summary),
        encoding="utf-8",
    )
    return [index_path, email_path, *written]


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--requests", type=Path, required=True)
    parser.add_argument("--exclusions", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--window-start", required=True)
    parser.add_argument("--window-end", required=True)
    parser.add_argument("--prepared-at", required=True)
    parser.add_argument("--mailbox", default="z6johnson@UCSD.EDU")
    parser.add_argument(
        "--coverage-note",
        type=Path,
        default=None,
        help="Optional Markdown file describing search coverage and known limits.",
    )
    parser.add_argument(
        "--coverage-summary",
        default="",
        help="Optional one-sentence coverage caveat for the email digest.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        written = build_report(
            args.registry,
            args.requests,
            args.exclusions,
            args.out,
            args.window_start,
            args.window_end,
        args.prepared_at,
        args.mailbox,
        args.coverage_note.read_text(encoding="utf-8") if args.coverage_note else "",
        args.coverage_summary,
    )
    except (OSError, ValueError, csv.Error) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    for path in written:
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
