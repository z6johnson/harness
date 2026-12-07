import csv
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from build_report import build_report  # noqa: E402


REGISTRY = [
    {
        "event_id": "alpha",
        "event_name": "Alpha Conference",
        "working_group": "WG1",
        "date_display": "February 12, 2027",
        "schedule": "10:00 a.m.-5:00 p.m. PT",
        "venue": "Test Venue",
        "cohosts": "UC Test",
        "aliases": "Alpha",
        "date_source": "Test fixture",
    },
    {
        "event_id": "beta",
        "event_name": "Beta Conference",
        "working_group": "WG2",
        "date_display": "March 1, 2027",
        "schedule": "9:00 a.m.-5:00 p.m. PT",
        "venue": "Test Venue",
        "cohosts": "UC Test",
        "aliases": "Beta",
        "date_source": "Test fixture",
    },
]

REQUEST = {
    "event_id": "alpha",
    "request_type": "attendance",
    "requester_name": "Ada Attendee",
    "requester_title": "Professor",
    "affiliation": "UC Test",
    "email": "ada@example.edu",
    "request_text": "I would like to attend. What are the next steps?",
    "received_utc": "2026-11-24T01:11:00Z",
    "thread_subject": "Alpha Conference Interest",
    "source_message_id": "message-1",
    "status": "open",
    "response_text": "",
    "response_utc": "",
    "response_message_id": "",
    "notes": "Fixture request.",
}

EXCLUSION = {
    "received_utc": "2026-11-24T18:00:00Z",
    "event_id": "alpha",
    "thread_subject": "Invitee Recommendations",
    "sender": "Planner",
    "category": "recommended_invitee",
    "reason": "Recommendation only; not an attendee request.",
    "source_message_id": "message-2",
}


def write_csv(path, rows, fieldnames=None):
    fieldnames = fieldnames or list(rows[0])
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


class BuildReportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.registry = self.root / "events.csv"
        write_csv(self.registry, REGISTRY)

    def tearDown(self):
        self.temp.cleanup()

    def run_build(self, request_rows, exclusion_rows=()):
        requests_path = self.root / "requests.csv"
        exclusions_path = self.root / "exclusions.csv"
        write_csv(requests_path, request_rows, list(REQUEST))
        write_csv(exclusions_path, exclusion_rows, list(EXCLUSION))
        return build_report(
            self.registry,
            requests_path,
            exclusions_path,
            self.root / "out",
            "2026-11-23",
            "2026-11-30T08:51",
            "2026-11-30T08:51",
            "test@example.edu",
        )

    def test_one_request_and_one_zero_event(self):
        written = self.run_build([REQUEST], [EXCLUSION])
        self.assertEqual(4, len(written))
        index = (self.root / "out" / "README.md").read_text(encoding="utf-8")
        alpha = (self.root / "out" / "alpha.md").read_text(encoding="utf-8")
        beta = (self.root / "out" / "beta.md").read_text(encoding="utf-8")
        self.assertIn("**Result:** 1 request across 2 events (1 attendance); 1 open; 0 confirmed.", index)
        self.assertIn("**Request type:** Attendance", alpha)
        self.assertIn("Ada Attendee", alpha)
        self.assertIn("`message-1`", alpha)
        self.assertIn("recommended_invitee", alpha)
        self.assertIn("No conference requests or participation interest found.", beta)
        email = (self.root / "out" / "email-ready.md").read_text(encoding="utf-8")
        self.assertIn("Subject: UC AI Conference Series requests", email)
        self.assertIn("Ada Attendee, UC Test - Attendance - Open - next steps not confirmed.", email)
        self.assertIn("No requests found.", email)

    def test_empty_event_still_gets_a_report(self):
        self.run_build([], [])
        beta = (self.root / "out" / "beta.md").read_text(encoding="utf-8")
        self.assertIn("No conference requests or participation interest found.", beta)

    def test_speaker_and_contributor_requests_are_retained(self):
        speaker = dict(
            REQUEST,
            requester_name="Sam Speaker",
            request_type="speaker",
            request_text="Would you consider an exception so I could submit a short talk?",
            source_message_id="message-speaker",
        )
        contributor = dict(
            REQUEST,
            event_id="beta",
            requester_name="Cora Contributor",
            request_type="contributor",
            request_text="I'm interested in contributing to the program.",
            source_message_id="message-contributor",
        )
        self.run_build([REQUEST, speaker, contributor], [])
        alpha = (self.root / "out" / "alpha.md").read_text(encoding="utf-8")
        beta = (self.root / "out" / "beta.md").read_text(encoding="utf-8")
        index = (self.root / "out" / "README.md").read_text(encoding="utf-8")
        self.assertIn("2 requests (1 attendance, 1 speaker)", alpha)
        self.assertIn("**Request type:** Speaker or talk", alpha)
        self.assertIn("1 request (1 contributor)", beta)
        self.assertIn("**Request type:** Contributor", beta)
        self.assertIn("3 requests across 2 events (1 attendance, 1 speaker, 1 contributor)", index)

    def test_rejects_unknown_request_type(self):
        row = dict(REQUEST, request_type="planning")
        with self.assertRaisesRegex(ValueError, "unknown request_type"):
            self.run_build([row], [])

    def test_coverage_note_is_rendered(self):
        requests_path = self.root / "requests.csv"
        exclusions_path = self.root / "exclusions.csv"
        coverage_path = self.root / "coverage.md"
        write_csv(requests_path, [REQUEST], list(REQUEST))
        write_csv(exclusions_path, [EXCLUSION], list(EXCLUSION))
        coverage_path.write_text("Shared mailbox was not reachable.", encoding="utf-8")
        build_report(
            self.registry,
            requests_path,
            exclusions_path,
            self.root / "out",
            "2026-11-23",
            "2026-11-30T08:51",
            "2026-11-30T08:51",
            "test@example.edu",
            "Shared mailbox was not reachable.",
            "Shared mailbox was not reachable.",
        )
        index = (self.root / "out" / "README.md").read_text(encoding="utf-8")
        email = (self.root / "out" / "email-ready.md").read_text(encoding="utf-8")
        self.assertIn("## Coverage And Limits", index)
        self.assertIn("Shared mailbox was not reachable.", index)
        self.assertIn("Coverage note: Shared mailbox was not reachable.", email)

    def test_rejects_request_outside_window(self):
        row = dict(REQUEST, received_utc="2026-11-22T23:59:00Z")
        with self.assertRaisesRegex(ValueError, "outside the report window"):
            self.run_build([row], [])

    def test_rejects_unknown_event(self):
        row = dict(REQUEST, event_id="missing")
        with self.assertRaisesRegex(ValueError, "unknown event_id"):
            self.run_build([row], [])

    def test_rejects_duplicate_source(self):
        row = dict(REQUEST, requester_name="Another Person")
        with self.assertRaisesRegex(ValueError, "repeats source_message_id"):
            self.run_build([REQUEST, row], [])


if __name__ == "__main__":
    unittest.main()
