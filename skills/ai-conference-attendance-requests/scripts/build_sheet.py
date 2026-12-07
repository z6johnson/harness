#!/usr/bin/env python3
"""Build the Google-Sheets-ready CSV for the weekly request artifact.

Layout, top to bottom: headline counts, a per-event summary, one priority-sorted row per
requester, and the coverage caveat. Import it into Sheets and the whole week is on one tab.
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Sequence
from zoneinfo import ZoneInfo


PT = ZoneInfo("America/Los_Angeles")
TYPE_ORDER = ["attendance", "participation", "speaker", "contributor"]

# (priority, label, needle, next step). First match wins, so specific asks come first.
ACTIONS = [
    ("1 - Decide", "invitation letter", "Confirm eligibility and issue the visa-support invitation letter"),
    ("1 - Decide", "earlier registration", "Check the mid-November online registration and confirm it was received"),
    ("1 - Decide", "exception so i could submit", "Decide the UC lead-author exception for a short talk"),
    ("1 - Decide", "guest option", "Confirm an in-person seat or the livestream, and answer Annie's registration and guest question"),
    ("1 - Decide", "help as planning continues", "Confirm participation and take up the UCSF ci2 planning offer"),
    ("1 - Decide", "would you please invite me", "Decide on the participation invitation"),
    ("2 - Reply", "virtual", "Send the virtual registration link"),
    ("2 - Reply", "student collaborator", "Reply on the pathway for an external undergraduate to contribute"),
    ("2 - Reply", "what is needed to be able to attend", "Send the registration steps and eligibility note"),
    ("2 - Reply", "livestream", "Send the livestream details"),
    ("3 - Invite", "", "Send the registration or invitation link and confirm a seat"),
]


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def to_pt(value: str) -> datetime:
    return datetime.fromisoformat(value.strip().replace("Z", "+00:00")).astimezone(PT)


def stamp(value: str) -> str:
    local = to_pt(value)
    return f"{local.strftime('%b')} {local.day}, {local.strftime('%I:%M %p').lstrip('0')} PT"


def first_sentence(text: str, limit: int = 140) -> str:
    """One sentence keeps the Ask column readable; the full text stays in the audit files."""
    clean = re.sub(r"\s+", " ", text).strip()
    clean = re.sub(r"^\.\.\.\s*", "", clean)
    clean = re.sub(
        r"\b(Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\.",
        lambda match: match.group(1) + "\x00",
        clean,
    )
    sentence = re.split(r"(?<=[.?!])\s", clean, maxsplit=1)[0]
    sentence = sentence.replace("\x00", ".")
    if len(sentence) > limit:
        window = sentence[:limit]
        cut = max(window.rfind(", "), window.rfind("; "))
        if cut < limit * 0.6:
            cut = window.rfind(" ")
        sentence = f"{sentence[:cut].rstrip(',;')} ..."
    return sentence


def action_for(row: dict[str, str]) -> tuple[str, str]:
    haystack = f"{row.get('request_text', '')} {row.get('notes', '')}".lower()
    for priority, needle, action in ACTIONS:
        if needle and needle in haystack:
            return priority, action
    if row["request_type"] in {"participation", "speaker", "contributor"}:
        return "2 - Reply", action_for_type(row["request_type"])
    return "3 - Invite", "Send the registration or invitation link and confirm a seat"


def action_for_type(request_type: str) -> str:
    return {
        "participation": "Reply on the participation role and next step",
        "speaker": "Reply on the speaking slot and submission route",
        "contributor": "Reply with the contribution pathway",
    }.get(request_type, "Reply with the next step")


def breakdown(rows: Sequence[dict[str, str]]) -> str:
    counts = Counter(row["request_type"] for row in rows)
    parts = [f"{counts[name]} {name}" for name in TYPE_ORDER if counts.get(name)]
    return ", ".join(parts) if parts else "-"


def coverage_lines(requests, exclusions, bundle_items: int, forwards: int) -> list[str]:
    open_count = sum(1 for row in requests if row["status"] == "open")
    return [
        f"Intake: {bundle_items} exported messages in the forwarded weekly bundle plus {forwards} later forward. "
        f"{len(requests) + 1} messages with a personal ask, {len(requests)} people after collapsing resends.",
        "Mailbox: z6johnson@UCSD.EDU only. zjohnson@ucop.edu and the shared ai@ucop.edu mailbox are not reachable from this "
        "connection, so the count is complete for what was forwarded and a lower bound on the shared inbox.",
        "Window: November 23, 12:00 AM PT through November 30, 1:20 PM PT. Includes two Junk-delivered requests and a 9:04 AM arrival.",
        f"Status: no registration confirmation, invitation, or accepted slot was found, so all {open_count} requests are open. "
        "Type separates a plain seat request from a request to be involved, to speak, or to contribute.",
        f"Audit: verbatim request text, source message IDs, and {len(exclusions)} reviewed-but-excluded threads are in the week's "
        "report folder, with the email-ready digest and the full coverage note.",
    ]


def build_rows(events, requests, exclusions, prepared: str, bundle_items: int, forwards: int) -> list[list[str]]:
    total_open = sum(1 for row in requests if row["status"] == "open")
    rows: list[list[str]] = [
        ["UC AI Conference Series - weekly requests"],
        [f"Week of November 23-30, 2026  |  prepared {prepared} PT  |  intake: forwarded ai@ucop.edu mail"],
        [f"{len(requests)} requests  |  {breakdown(requests)}  |  {total_open} open  |  0 confirmed"],
        [],
        ["BY EVENT", "Conference", "Requests", "Breakdown", "Open"],
    ]
    by_event = defaultdict(list)
    for row in requests:
        by_event[row["event_id"]].append(row)
    for event in events:
        event_rows = by_event.get(event["event_id"], [])
        rows.append([
            event["event_name"],
            event["date_display"],
            str(len(event_rows)),
            breakdown(event_rows),
            str(sum(1 for item in event_rows if item["status"] == "open")),
        ])
    rows.append(["Total", "", str(len(requests)), breakdown(requests), str(total_open)])
    rows.extend([
        [],
        ["Priority", "Type", "Received (PT)", "Requester", "Affiliation", "Ask", "Next step", "Status", "Owner", "Decision"],
    ])

    ranked = []
    for row in requests:
        priority, action = action_for(row)
        ranked.append((priority, row["received_utc"], row, action))
    for priority, _, row, action in sorted(ranked, key=lambda item: (item[0], item[1])):
        rows.append([
            priority,
            row["request_type"].capitalize(),
            stamp(row["received_utc"]),
            row["requester_name"],
            row["affiliation"],
            first_sentence(row["request_text"]),
            action,
            row["status"].capitalize(),
            "",
            "",
        ])

    rows.extend([[], ["COVERAGE AND LIMITS"]])
    for line in coverage_lines(requests, exclusions, bundle_items, forwards):
        rows.append([re.sub(r"\s+", " ", line).strip()])
    return rows


def write_sheet(rows: Sequence[Sequence[str]], path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        csv.writer(handle).writerows(rows)
    return path


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--requests", type=Path, required=True)
    parser.add_argument("--exclusions", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--prepared", required=True, help="Display string, e.g. 'November 30, 2026 1:20 PM'.")
    parser.add_argument("--bundle-items", type=int, default=27)
    parser.add_argument("--forwards", type=int, default=1)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        events = read_csv(args.registry)
        requests = read_csv(args.requests)
        exclusions = read_csv(args.exclusions)
        rows = build_rows(events, requests, exclusions, args.prepared, args.bundle_items, args.forwards)
        path = write_sheet(rows, args.out)
    except (OSError, ValueError, csv.Error) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
