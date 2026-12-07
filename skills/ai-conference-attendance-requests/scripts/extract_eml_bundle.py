#!/usr/bin/env python3
"""Flatten exported .eml messages into a readable header and body manifest.

Reads a folder of exported messages and writes one row per message with decoded
headers, the received time in UTC, and the text body. Attachments are listed by
name only; they are never written to disk or opened.
"""

from __future__ import annotations

import argparse
import csv
import sys
from datetime import timezone
from email import policy
from email.message import Message
from email.parser import BytesParser
from email.utils import getaddresses, parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Iterable, Sequence


FIELDS = [
    "file_name",
    "from",
    "to",
    "cc",
    "subject",
    "date_utc",
    "message_id",
    "in_reply_to",
    "references",
    "attachments",
    "body",
]
BLOCK_TAGS = {"br", "div", "p", "li", "tr", "h1", "h2", "h3", "h4", "blockquote", "table"}


class _HtmlToText(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "head"}:
            self._skip += 1
        elif tag in BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "head"} and self._skip:
            self._skip -= 1
        elif tag in BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)

    def text(self) -> str:
        return normalize("\n".join(self.parts))


def normalize(text: str) -> str:
    lines = [line.strip() for line in text.replace("\r\n", "\n").split("\n")]
    collapsed: list[str] = []
    for line in lines:
        if not line and (not collapsed or not collapsed[-1]):
            continue
        collapsed.append(line)
    return "\n".join(collapsed).strip()


def html_to_text(html: str) -> str:
    parser = _HtmlToText()
    parser.feed(html)
    parser.close()
    return parser.text()


def part_text(part: Message) -> str:
    try:
        content = part.get_content()
    except (LookupError, ValueError):
        payload = part.get_payload(decode=True) or b""
        content = payload.decode(part.get_content_charset() or "utf-8", "replace")
    if not isinstance(content, str):
        return ""
    if part.get_content_subtype() == "html":
        return html_to_text(content)
    return normalize(content)


def message_body(msg: Message) -> str:
    if not msg.is_multipart():
        return part_text(msg) if msg.get_content_maintype() == "text" else ""
    for wanted in ("plain", "html"):
        for part in msg.walk():
            if part.is_multipart() or part.get_content_disposition() == "attachment":
                continue
            if part.get_content_maintype() == "text" and part.get_content_subtype() == wanted:
                text = part_text(part)
                if text:
                    return text
    return ""


def attachment_names(msg: Message) -> str:
    names = [
        part.get_filename() or "(unnamed)"
        for part in msg.walk()
        if part.get_content_disposition() == "attachment"
    ]
    return "; ".join(names)


def header(msg: Message, name: str) -> str:
    return str(msg.get(name, "") or "").strip()


def address_list(msg: Message, name: str) -> str:
    return ", ".join(address for _, address in getaddresses([header(msg, name)]) if address)


def received_utc(msg: Message) -> str:
    raw = header(msg, "Date")
    try:
        parsed = parsedate_to_datetime(raw)
    except (TypeError, ValueError):
        return ""
    if parsed is None:
        return ""
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def summarize(path: Path) -> dict[str, str]:
    msg = BytesParser(policy=policy.default).parsebytes(path.read_bytes())
    return {
        "file_name": path.name,
        "from": address_list(msg, "From"),
        "to": address_list(msg, "To"),
        "cc": address_list(msg, "Cc"),
        "subject": header(msg, "Subject"),
        "date_utc": received_utc(msg),
        "message_id": header(msg, "Message-ID") or header(msg, "Message-Id"),
        "in_reply_to": header(msg, "In-Reply-To"),
        "references": header(msg, "References"),
        "attachments": attachment_names(msg),
        "body": message_body(msg),
    }


def collect(input_dir: Path) -> list[dict[str, str]]:
    paths = sorted(input_dir.glob("*.eml"))
    if not paths:
        raise ValueError(f"no .eml files found in {input_dir}")
    rows = [summarize(path) for path in paths]
    return sorted(rows, key=lambda row: (row["date_utc"], row["file_name"]))


def write_csv(rows: Iterable[dict[str, str]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def write_inventory(rows: Iterable[dict[str, str]], path: Path) -> None:
    fields = [field for field in FIELDS if field != "body"]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row[field] for field in fields})


def print_text(rows: Iterable[dict[str, str]]) -> None:
    for index, row in enumerate(rows, start=1):
        print(f"===== {index}. {row['subject']}")
        for field in ("file_name", "date_utc", "from", "to", "cc", "message_id", "in_reply_to"):
            value = row[field]
            if value:
                print(f"{field}: {value}")
        if row["attachments"]:
            print(f"attachments: {row['attachments']}")
        print("")
        print(row["body"])
        print("")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="Folder of exported .eml files.")
    parser.add_argument("--out", type=Path, default=None, help="Optional manifest CSV path.")
    parser.add_argument(
        "--inventory",
        type=Path,
        default=None,
        help="Optional header-only inventory path, without message bodies.",
    )
    parser.add_argument(
        "--format",
        choices=("text", "csv", "both"),
        default="text",
        help="Print readable blocks, write a CSV manifest, or both.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        rows = collect(args.input)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if args.format in {"csv", "both"}:
        if args.out:
            write_csv(rows, args.out)
        else:
            writer = csv.DictWriter(sys.stdout, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(rows)
    if args.inventory:
        write_inventory(rows, args.inventory)
    if args.format in {"text", "both"}:
        print_text(rows)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
