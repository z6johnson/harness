import csv
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from build_sheet import build_rows, first_sentence  # noqa: E402


EVENTS = [
    {"event_id": "alpha", "event_name": "Alpha Conference", "date_display": "February 12, 2027"},
    {"event_id": "beta", "event_name": "Beta Conference", "date_display": "March 1, 2027"},
]


def request(**overrides):
    row = {
        "event_id": "alpha",
        "request_type": "attendance",
        "requester_name": "Ada Attendee",
        "affiliation": "UC Test",
        "email": "ada@example.edu",
        "request_text": "I would like to attend. What are the next steps?",
        "received_utc": "2026-11-24T01:11:00Z",
        "thread_subject": "Alpha Conference Interest",
        "source_message_id": "message-1",
        "status": "open",
        "notes": "",
    }
    row.update(overrides)
    return row


class BuildSheetTests(unittest.TestCase):
    def rows(self, requests, exclusions=()):
        return build_rows(EVENTS, requests, list(exclusions), "November 30, 2026 1:20 PM", 27, 1)

    def test_summary_counts_and_zero_events(self):
        rows = self.rows([request()])
        flat = [" | ".join(cell for cell in row if cell) for row in rows]
        self.assertIn("1 requests", flat[2])
        self.assertTrue(any(line.startswith("Total | ") and "| 1 |" in line for line in flat))
        self.assertTrue(any(line.startswith("Beta Conference | March 1, 2027 | 0") for line in flat))

    def test_requests_are_sorted_by_priority_then_time(self):
        rows = self.rows([
            request(requester_name="Later Invite", received_utc="2026-11-25T18:00:00Z"),
            request(
                requester_name="Visa Ask",
                received_utc="2026-11-26T18:00:00Z",
                request_text="I would appreciate an official invitation letter for my visa.",
            ),
        ])
        table = [row for row in rows if len(row) == 10][1:]
        self.assertEqual("Visa Ask", table[0][3])
        self.assertEqual("1 - Decide", table[0][0])
        self.assertEqual("Later Invite", table[1][3])

    def test_speaker_exception_is_a_decision(self):
        rows = self.rows([
            request(
                requester_name="Talk Ask",
                request_type="speaker",
                request_text="Would you consider an exception so I could submit a short talk?",
            )
        ])
        table = [row for row in rows if len(row) == 10][1:]
        self.assertEqual("1 - Decide", table[0][0])
        self.assertIn("lead-author", table[0][6])

    def test_coverage_states_the_mailbox_limit(self):
        rows = self.rows([request()], [{"received_utc": "2026-11-24T18:00:00Z"}])
        text = " ".join(row[0] for row in rows if len(row) == 1)
        self.assertIn("z6johnson@UCSD.EDU only", text)
        self.assertIn("not reachable", text)
        self.assertIn("1 reviewed-but-excluded threads", text)

    def test_first_sentence_keeps_month_abbreviations(self):
        text = "I am writing to attend the conference on Feb. 12th, 2027. Thanks."
        self.assertEqual("I am writing to attend the conference on Feb. 12th, 2027.", first_sentence(text))

    def test_first_sentence_trims_long_text_at_a_clause(self):
        text = (
            "I would appreciate the opportunity to attend the conference in person on 12 February 2027, "
            "subject to eligibility and availability, and I would be glad to share further information about my work."
        )
        trimmed = first_sentence(text)
        self.assertTrue(trimmed.endswith("..."))
        self.assertNotIn("I would be glad", trimmed)
        self.assertLessEqual(len(trimmed), 146)


if __name__ == "__main__":
    unittest.main()
