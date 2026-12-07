import base64
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from extract_eml_bundle import collect, summarize  # noqa: E402


QUOTED_PRINTABLE = """From: Ada Attendee <ada@example.edu>
To: ai@ucop.edu
Subject: Interest in attending
Date: Mon, 23 Nov 2026 17:11:00 -0800
Message-ID: <one@example.edu>
MIME-Version: 1.0
Content-Type: text/plain; charset="utf-8"
Content-Transfer-Encoding: quoted-printable

I=E2=80=99d like to attend the confer=
ence.
"""


def base64_html_message() -> str:
    html = "<html><body><p>I would value the chance to attend.</p></body></html>"
    encoded = base64.b64encode(html.encode("utf-8")).decode("ascii")
    return (
        "From: Sam Speaker <sam@example.org>\n"
        "To: ai@ucop.edu\n"
        "Subject: Speaker question\n"
        "Date: Tue, 24 Nov 2026 09:00:00 +0000\n"
        "Message-ID: <two@example.org>\n"
        'MIME-Version: 1.0\n'
        'Content-Type: multipart/mixed; boundary="BOUND"\n'
        "\n"
        "--BOUND\n"
        'Content-Type: text/html; charset="utf-8"\n'
        "Content-Transfer-Encoding: base64\n"
        "\n"
        f"{encoded}\n"
        "--BOUND\n"
        'Content-Type: application/pdf; name="invite.pdf"\n'
        'Content-Disposition: attachment; filename="invite.pdf"\n'
        "Content-Transfer-Encoding: base64\n"
        "\n"
        "JVBERi0=\n"
        "--BOUND--\n"
    )


class ExtractBundleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_decodes_quoted_printable_body_and_date(self):
        path = self.root / "one.eml"
        path.write_bytes(QUOTED_PRINTABLE.encode("utf-8"))
        row = summarize(path)
        self.assertEqual("I’d like to attend the conference.", row["body"])
        self.assertEqual("2026-11-24T01:11:00Z", row["date_utc"])
        self.assertEqual("<one@example.edu>", row["message_id"])

    def test_reads_html_body_and_lists_attachments_without_writing_them(self):
        path = self.root / "two.eml"
        path.write_bytes(base64_html_message().encode("utf-8"))
        row = summarize(path)
        self.assertEqual("I would value the chance to attend.", row["body"])
        self.assertEqual("invite.pdf", row["attachments"])
        self.assertEqual(["two.eml"], [item.name for item in self.root.iterdir()])

    def test_collect_orders_by_received_time(self):
        (self.root / "two.eml").write_bytes(base64_html_message().encode("utf-8"))
        (self.root / "one.eml").write_bytes(QUOTED_PRINTABLE.encode("utf-8"))
        rows = collect(self.root)
        self.assertEqual(["one.eml", "two.eml"], [row["file_name"] for row in rows])

    def test_empty_folder_raises(self):
        with self.assertRaisesRegex(ValueError, "no .eml files"):
            collect(self.root)


if __name__ == "__main__":
    unittest.main()
