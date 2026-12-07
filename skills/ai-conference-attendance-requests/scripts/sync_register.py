#!/usr/bin/env python3
"""Rebuild the Excel roster from the Google working-group sheet.

Conference requests never belong in either register; they live in the weekly
report and its Google Sheet. The Google sheet is the source of truth for roster
rows. The Excel export is a stale snapshot that also drops three Google columns
(Assignment, Notes, Faculty Profile), so this script rewrites rows 2..n from
Google and preserves the Excel-only Assistant column.
"""

import argparse
import copy
import csv
import json
import sys
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

SHEET = "Working Groups"
HEADER_ROWS = 1
COL = {"wg": 1, "group": 2, "role": 3, "name": 4, "title": 5,
       "org": 6, "email": 7, "assistant": 8, "confirmed": 9,
       "assignment": 10, "notes": 11, "faculty": 12}
LAST_COL = COL["faculty"]
TAIL_WIDTHS = {COL["assignment"]: 24, COL["notes"]: 72, COL["faculty"]: 40}

GROUP_ORDER = [
    "AI in Health",
    "AI in Learning & Work",
    "AI to Protect Humans & Humanity",
    "AI for Discovery & Innovation",
    "AI and the Public Good",
]


def ensure_tail_columns(ws):
    """Restore the Google fields the Excel export drops: J, K, L."""
    for key, label in (("assignment", "Assignment"), ("notes", "Notes"),
                       ("faculty", "Faculty Profile")):
        header = ws.cell(row=HEADER_ROWS, column=COL[key])
        if not header.value:
            header.value = label
            header._style = copy.copy(ws.cell(row=HEADER_ROWS, column=COL["confirmed"])._style)
            header.alignment = Alignment(horizontal="left", vertical="top")
        letter = get_column_letter(COL[key])
        if (ws.column_dimensions[letter].width or 0) < 20:
            ws.column_dimensions[letter].width = TAIL_WIDTHS[COL[key]]


def records_from_values(values):
    header, rows = values[0], values[1:]
    index = {name.strip(): i for i, name in enumerate(header)}
    needed = ["Working Group", "Name", "Campus", "Title", "Role",
              "Assignment", "Notes", "Email", "Confirmed"]
    faculty_key = next((name for name in header if name.strip().startswith("Faculty")), None)
    if faculty_key is None:
        raise SystemExit("Google header missing: Faculty Profile")
    missing = [name for name in needed if name not in index]
    if missing:
        raise SystemExit("Google header missing: {}".format(", ".join(missing)))
    records = []
    for row in rows:
        row = list(row) + [""] * (len(header) - len(row))
        if not row[index["Working Group"]].strip():
            continue
        record = {name: row[index[name]] for name in needed}
        record["Faculty"] = row[index[faculty_key]]
        records.append(record)
    return records, index


def load_google(path):
    return records_from_values(json.loads(Path(path).read_text(encoding="utf-8"))["values"])


def load_google_csv(path):
    with Path(path).open(newline="", encoding="utf-8") as handle:
        return records_from_values([row for row in csv.reader(handle)])


def main(argv=None):
    parser = argparse.ArgumentParser()
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--google-json", type=Path,
                        help="Snapshot of the Sheets API values array")
    source.add_argument("--google-csv", type=Path,
                        help="Raw CSV export of the Google roster (preferred)")
    parser.add_argument("--register", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)

    records, index = (load_google_csv(args.google_csv) if args.google_csv
                      else load_google(args.google_json))
    wb = openpyxl.load_workbook(args.register)
    ws = wb[SHEET]

    styles = {c: copy.copy(ws.cell(row=HEADER_ROWS + 1, column=c)._style)
              for c in range(1, 10)}
    assistants = {}
    for row in range(HEADER_ROWS + 1, ws.max_row + 1):
        email = (ws.cell(row=row, column=COL["email"]).value or "").strip().lower()
        if email and ws.cell(row=row, column=COL["assistant"]).value:
            assistants[email] = ws.cell(row=row, column=COL["assistant"]).value

    for merged in list(ws.merged_cells.ranges):
        ws.unmerge_cells(str(merged))
    for row in range(HEADER_ROWS + 1, ws.max_row + 1):
        for column in range(1, LAST_COL + 1):
            cell = ws.cell(row=row, column=column)
            cell.value = None
            cell._style = copy.copy(styles.get(column, styles[4]))

    ensure_tail_columns(ws)
    for column, width in TAIL_WIDTHS.items():
        ws.column_dimensions[get_column_letter(column)].width = width

    wg_numbers = {name: number for number, name in enumerate(GROUP_ORDER, start=1)}
    unknown = {r["Working Group"] for r in records} - set(wg_numbers)
    if unknown:
        raise SystemExit("Unknown working group(s): {}".format(", ".join(sorted(unknown))))

    left = Alignment(horizontal="left", vertical="top")
    wrap = Alignment(horizontal="left", vertical="top", wrap_text=True)
    center = Alignment(horizontal="center", vertical="top")
    group_position = {}

    row = HEADER_ROWS + 1
    for record in records:
        group = record["Working Group"]
        group_position[group] = group_position.get(group, 0) + 1
        values = {
            "wg": wg_numbers[group],
            "group": group,
            "role": record["Role"],
            "name": record["Name"],
            "title": record["Title"],
            "org": record["Campus"],
            "email": record["Email"],
            "assistant": assistants.get((record["Email"] or "").strip().lower()),
            "confirmed": record["Confirmed"],
            "assignment": record["Assignment"],
            "notes": record["Notes"],
            "faculty": record["Faculty"],
        }
        for key, value in values.items():
            cell = ws.cell(row=row, column=COL[key], value=value if value != "" else None)
            cell._style = copy.copy(styles.get(COL[key], styles[4]))
        ws.cell(row=row, column=COL["wg"]).alignment = center
        for key in ("assignment", "notes", "faculty"):
            ws.cell(row=row, column=COL[key]).alignment = wrap if key == "notes" else left
        row += 1

    roster_end = row - 1

    ws.auto_filter.ref = "A{0}:{1}{2}".format(
        HEADER_ROWS, get_column_letter(LAST_COL), roster_end)
    ws.freeze_panes = "A2"
    wb.save(args.out)

    print("Roster rows: {} ({} working groups).".format(
        roster_end - HEADER_ROWS, len(group_position)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
