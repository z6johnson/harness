import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

import openpyxl
from openpyxl.styles import Font, PatternFill


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from sync_register import main  # noqa: E402


GOOGLE_HEADER = ["Working Group", "Name", "Campus", "Title", "Role",
                 "Assignment", "Notes", "Faculty Proile", "Email", "Confirmed"]


def build_register(path):
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "Working Groups"
    sheet.append(["WG #", "Working Group (WG) Title", "Role", "Name", "Title",
                  "Organization", "Email", "Assistant", "Confirmed"])
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFFFF")
        cell.fill = PatternFill("solid", fgColor="FF1F1F1F")
    sheet.append([1, "AI in Health", "Member", "Old Name", "Stale title",
                  "UC Test", "keep@example.edu", "Pat Assistant", "YES"])
    sheet.append([1, "AI in Health", "Nominee", "Dropped Person", "Gone",
                  "UC Test", "gone@example.edu", None, "YES"])
    sheet.auto_filter.ref = "A1:I3"
    sheet.freeze_panes = "A2"
    workbook.save(path)


class SyncRegisterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        directory = Path(self.tmp.name)
        self.register = directory / "register.xlsx"
        self.out = directory / "out.xlsx"
        self.google = directory / "google.json"
        build_register(self.register)
        values = [
            GOOGLE_HEADER,
            ["AI in Health", "New Name", "UC Test", "Fresh title", "Member",
             "Program Committee", "Working group nomination", "New Name Profile",
             "keep@example.edu", "YES"],
            ["AI in Health", "Second Person", "UC Test", "Another title", "Nominee",
             "", "", "", "second@example.edu", ""],
            ["", "", "", "", "", "", "", "", "", ""],
            ["AI for Discovery & Innovation", "Third Person", "UC Test", "Third title", "",
             "", "", "", "third@example.edu", "YES"],
        ]
        self.google.write_text(json.dumps({"values": values}), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def run_sync(self):
        self.assertEqual(main([
            "--google-json", str(self.google), "--register", str(self.register),
            "--out", str(self.out)]), 0)
        return openpyxl.load_workbook(self.out)["Working Groups"]

    def test_rebuilds_roster_from_google(self):
        sheet = self.run_sync()
        self.assertEqual(sheet.cell(2, 4).value, "New Name")
        self.assertEqual(sheet.cell(2, 5).value, "Fresh title")
        self.assertEqual(sheet.cell(2, 10).value, "Program Committee")
        self.assertEqual(sheet.cell(2, 11).value, "Working group nomination")
        self.assertEqual(sheet.cell(2, 12).value, "New Name Profile")
        self.assertEqual(sheet.cell(3, 4).value, "Second Person")
        self.assertEqual(sheet.cell(4, 1).value, 4)
        self.assertEqual(sheet.cell(4, 2).value, "AI for Discovery & Innovation")
        names = [sheet.cell(r, 4).value for r in range(2, 5)]
        self.assertNotIn("Dropped Person", names)
        self.assertEqual(names, ["New Name", "Second Person", "Third Person"])

    def test_preserves_excel_only_assistant_column(self):
        sheet = self.run_sync()
        self.assertEqual(sheet.cell(2, 8).value, "Pat Assistant")

    def test_roster_only_with_no_conference_block(self):
        sheet = self.run_sync()
        self.assertEqual(sheet.max_row, 4)
        self.assertEqual(sheet.auto_filter.ref, "A1:L4")
        values = [str(sheet.cell(r, c).value or "") for r in range(1, 5) for c in range(1, 13)]
        self.assertFalse([v for v in values if "CONFERENCE" in v.upper()])

    def test_accepts_raw_csv_export(self):
        csv_path = Path(self.tmp.name) / "roster.csv"
        with csv_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(GOOGLE_HEADER)
            writer.writerow(["AI in Health", "Csv Person", "UC Test", "CSV title", "Member",
                             "Program Committee", "note", "profile", "csv@example.edu", "YES"])
        self.assertEqual(main([
            "--google-csv", str(csv_path), "--register", str(self.register),
            "--out", str(self.out)]), 0)
        sheet = openpyxl.load_workbook(self.out)["Working Groups"]
        self.assertEqual(sheet.cell(2, 4).value, "Csv Person")
        self.assertEqual(sheet.cell(2, 12).value, "profile")


if __name__ == "__main__":
    unittest.main()
