#!/usr/bin/env python3
"""End-to-end invariants for the CFP review skill."""

from __future__ import annotations

import csv
import http.client
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path


SKILL_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = SKILL_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

from cfp_data import load_json, load_submissions, manual_review_flags, validate_scores, write_json_atomic  # noqa: E402
import cfp_sync  # noqa: E402
from model_contract import DEFAULT_CAPABILITIES, default_plan, resolve_plan  # noqa: E402
from cfp_watch import (  # noqa: E402
    claim,
    mark_done,
    notify,
    operator_notice_status,
    record_operator_message,
    register,
    scan,
    watcher_role,
)
from review_web import render_review_page  # noqa: E402
from cfp_review import (  # noqa: E402
    approve,
    clear_generate,
    create_operator_notice,
    init_config,
    prepare_package,
    prepare_review,
    record_model_plan,
    record_doc,
    record_message,
    release,
    review_notice_status,
    run_week,
    status,
    wg_dir,
)
from review_web import ReviewApplication, ReviewHub, ReviewHTTPServer, DecisionStore  # noqa: E402
from workspace_defaults import WORKSPACE_DEFAULTS, load_effective_config  # noqa: E402


FIELDS = [
    "ID",
    "Completion time",
    "Survey (Optional): Campus",
    "Survey (Optional): Role",
    "Survey (Optional): Discipline or Unit",
    "Proposal Submission, Required: Full Name",
    "Work Email",
    "Survey (Optional): Contact Email",
    "Survey (Optional): How would you describe your current experience with AI in your health-related work?",
    "Survey (Optional): In one or two sentences, what is the most significant way AI has changed how you deliver care, conduct research, teach, or run operations over the past year?",
    "Survey (Optional): How is AI impacting patients, clinicians, caregivers, public health, or your research that no one has measured or discussed, and that you think the University needs to hear?",
    "Survey (Optional): What support do you most need that your campus, your health system, or UC systemwide is not yet providing (for example: access to AI tools or data, computing, training, or governance)?",
    "Proposal Submission: Which theme(s) connect with your proposed session?",
    "Proposal Submission: Share your proposal. (600 words max)",
    "Survey (Optional): Contact Full Name",
]


def score_entry(submission_id: str, title: str, scores: list[int]) -> dict:
    criteria = [
        "Program and theme relevance",
        "Approach or line of inquiry",
        "Evidence and outcomes",
        "Replicability and transferability",
        "Stakes and responsible use",
    ]
    return {
        "id": submission_id,
        "title": title,
        "subtitle": "A specific test session angle",
        "scores": [
            {"criterion": criterion, "score": score, "rationale": "Specific rationale tied to this test proposal and its stated evidence."}
            for criterion, score in zip(criteria, scores)
        ],
        "fit": "A concise fit summary for the test package.",
        "flags": ["Test limitation is visible"] if scores[2] < 2 else [],
    }


def planned_scores(entries: list[dict]) -> dict:
    plan = default_plan()
    return {
        "_meta": {
            "model_plan": plan,
            "model_plan_hash": plan["plan_hash"],
            "rubric_version": plan["rubric_version"],
            "prompt_versions": plan["prompt_versions"],
        },
        "submissions": entries,
    }


class WorkflowTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.home = Path(self.temp.name)
        init_config(self.home)
        config = load_json(self.home / "config.json", {})
        config["teams"]["review_chat_id"] = "48:notes"
        for index in range(1, 6):
            group = config["working_groups"][f"wg{index}"]
            group["input_folder_id"] = f"input-folder-{index:02d}-abcdefghij"
            group["output_folder_id"] = f"output-folder-{index:02d}-abcdefghij"
        write_json_atomic(self.home / "config.json", config)

        self.csv_path = self.home / "inbox" / "wg1" / "wg1.csv"
        with self.csv_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=FIELDS)
            writer.writeheader()
            for sid, name, role, work_email, contact_email, proposal in [
                (
                    "S1",
                    "Ada Example",
                    "Faculty",
                    "ada@health.ucsd.edu",
                    "ada@health.ucsd.edu",
                    "Problem\nA strong proposal with methods, evidence, replication, and responsible use.\nEvidence\nReports measured results and limits.",
                ),
                (
                    "S2",
                    "Bea Example",
                    "Faculty",
                    "bea@example.com",
                    "bea@ucsd.edu",
                    "Problem\nA thin idea with no outcome evidence and no transfer plan.",
                ),
                (
                    "S3",
                    "Cy Example",
                    "Student",
                    "cy@ucsd.edu",
                    "cy@gmail.com",
                    "Approach\nA modest but usable proposal with some evidence and a clear limit.",
                ),
            ]:
                writer.writerow(
                    {
                        "ID": sid,
                        "Completion time": "11/24/2026 8:21",
                        "Survey (Optional): Campus": "UC San Diego",
                        "Survey (Optional): Role": role,
                        "Survey (Optional): Discipline or Unit": "Test Unit",
                        "Proposal Submission, Required: Full Name": name,
                        "Work Email": work_email,
                        "Survey (Optional): Contact Email": contact_email,
                        "Survey (Optional): How would you describe your current experience with AI in your health-related work?": "Piloting",
                        "Survey (Optional): In one or two sentences, what is the most significant way AI has changed how you deliver care, conduct research, teach, or run operations over the past year?": "It changed the work.",
                        "Survey (Optional): How is AI impacting patients, clinicians, caregivers, public health, or your research that no one has measured or discussed, and that you think the University needs to hear?": "There is an unmeasured effect.",
                        "Survey (Optional): What support do you most need that your campus, your health system, or UC systemwide is not yet providing (for example: access to AI tools or data, computing, training, or governance)?": "Shared evaluation support.",
                        "Proposal Submission: Which theme(s) connect with your proposed session?": "Public Health and Health Equity: Test",
                        "Proposal Submission: Share your proposal. (600 words max)": proposal,
                    }
                )
        self.scores_path = wg_dir(self.home, "wg1") / "scores.json"
        write_json_atomic(
            self.scores_path,
            planned_scores(
                [
                    score_entry("S1", "Strong test proposal", [2, 2, 2, 2, 2]),
                    score_entry("S2", "Thin test proposal", [0, 0, 0, 0, 1]),
                    score_entry("S3", "Modest test proposal", [1, 1, 1, 1, 1]),
                ]
            ),
        )
        self.manifest = prepare_review(self.home, "wg1", self.csv_path, self.scores_path, False)
        self.batch = load_json(wg_dir(self.home, "wg1") / "batch.json", {})

    def tearDown(self) -> None:
        self.temp.cleanup()

    def decide_all(self) -> None:
        store = DecisionStore(wg_dir(self.home, "wg1"))
        for sid, decision in [("S1", "accept"), ("S2", "reject"), ("S3", "accept")]:
            store.update(
                {
                    "submission_id": sid,
                    "decision": decision,
                    "note": "Reviewer note" if sid == "S1" else "",
                    "batch_fingerprint": self.batch["batch_fingerprint"],
                }
            )

    def approve_package(self) -> dict:
        manifest = prepare_package(self.home, "wg1")
        approve(self.home, "wg1", "package", manifest["manifest_hash"], "Zach", "")
        return manifest

    def review_app(self) -> ReviewApplication:
        return ReviewApplication(
            "wg1",
            wg_dir(self.home, "wg1"),
            self.batch["review_token"],
            self.batch["batch_fingerprint"],
            self.batch["submissions"],
            SKILL_ROOT / "assets" / "review.css",
            output_label="Output/WG1. AI and Health",
            folder_url="https://drive.google.com/drive/folders/output-folder-01-abcdefghij",
            stage_package=lambda: prepare_package(self.home, "wg1"),
            approve_package=lambda manifest_hash, approved_by, note: approve(
                self.home, "wg1", "package", manifest_hash, approved_by, note
            ),
            clear_package=lambda: clear_generate(self.home, "wg1"),
        )

    def test_new_csv_notice_is_automatic_and_recorded_once(self) -> None:
        notice = review_notice_status(self.home, "wg1")
        self.assertTrue(notice["pending"])
        self.assertEqual(notice["recipient"], "Mila")
        self.assertIn("A new WG1 CSV was uploaded", notice["message"])
        approval = load_json(wg_dir(self.home, "wg1") / "review" / "approval.json", {})
        self.assertTrue(approval.get("automatic"))
        self.assertEqual(approval.get("manifest_hash"), self.manifest["manifest_hash"])

        receipt = record_message(self.home, "wg1", "review", "review-message-1")
        self.assertEqual(receipt["message_id"], "review-message-1")
        notice = review_notice_status(self.home, "wg1")
        self.assertTrue(notice["sent"])
        self.assertFalse(notice["pending"])

    def test_generate_queues_a_review_complete_notice_for_zach(self) -> None:
        config = load_json(self.home / "config.json", {})
        config["teams"]["operator_chat_id"] = "operator-zach-chat"
        write_json_atomic(self.home / "config.json", config)
        self.decide_all()

        def stage_notice(payload: dict) -> None:
            create_operator_notice(self.home, "wg1", str(payload["manifest_hash"]), "Mila")

        app = ReviewApplication(
            "wg1",
            wg_dir(self.home, "wg1"),
            self.batch["review_token"],
            self.batch["batch_fingerprint"],
            self.batch["submissions"],
            SKILL_ROOT / "assets" / "review.css",
            output_label="Output/WG1. AI and Health",
            folder_url="https://drive.google.com/drive/folders/output-folder-01-abcdefghij",
            stage_package=lambda: prepare_package(self.home, "wg1"),
            approve_package=lambda manifest_hash, approved_by, note: approve(
                self.home, "wg1", "package", manifest_hash, approved_by, note
            ),
            clear_package=lambda: clear_generate(self.home, "wg1"),
            generate_notice=stage_notice,
        )
        app.generate()

        notice = operator_notice_status(self.home, "wg1")
        self.assertTrue(notice["pending"])
        self.assertEqual(notice["chat_id"], "operator-zach-chat")
        self.assertEqual(notice["recipient"], "Zach")
        self.assertIn("Mila completed the WG1 review", notice["message"])
        self.assertIn("2 accepted", notice["message"])
        self.assertEqual(len(scan(self.home)["notices"]), 1)

        receipt = record_operator_message(self.home, "wg1", "operator-message-1")
        self.assertEqual(receipt["message_id"], "operator-message-1")
        self.assertTrue(operator_notice_status(self.home, "wg1")["sent"])
        self.assertEqual(scan(self.home)["notices"], [])

    def test_review_page_is_neutral_and_has_no_reviewer_name(self) -> None:
        page = (wg_dir(self.home, "wg1") / "review.html").read_text(encoding="utf-8")
        self.assertNotIn("Mila's review", page)
        self.assertNotIn("Local file", page)

    def test_live_page_keeps_skipped_rows_visible(self) -> None:
        app = self.review_app()
        app.excluded = [{"row": "", "id": "S9", "reason": "already reviewed in a prior batch"}]

        page = app.page()

        self.assertIn("Not included from this CSV export.", page)
        self.assertIn("Submission (ID S9): already reviewed in a prior batch", page)

        self.assertIn('name="viewport"', page)
        self.assertEqual(page.count('aria-pressed="false"'), 6)
        self.assertIn('data-choice="accept"', page)
        self.assertNotIn('class="decision-btn choice-accept" type="button" data-decision', page)
        self.assertIn('<span class="flag flag-manual">Manual review</span>', page)
        self.assertIn("review-flag-manual", page)
        self.assertIn("Manual review: Work email is not from a UC domain (example.com).", page)
        self.assertIn("http://review.localhost:8765", self.manifest["review_url"])
        raw_url_line = self.manifest["teams"]["message"].splitlines()[1]
        self.assertTrue(raw_url_line.startswith("Open the WG1 review: http://"))
        self.assertNotIn("localUrl", page)

    def test_builtin_workspace_requires_no_config_file(self) -> None:
        config = load_effective_config(self.home / "missing-config.json")
        self.assertEqual(
            config["working_groups"]["wg1"]["input_folder_id"],
            WORKSPACE_DEFAULTS["working_groups"]["wg1"]["input_folder_id"],
        )
        self.assertEqual(
            config["working_groups"]["wg5"]["output_folder_id"],
            WORKSPACE_DEFAULTS["working_groups"]["wg5"]["output_folder_id"],
        )
        self.assertTrue(config["teams"]["review_chat_id"].startswith("19:"))
        self.assertEqual(config["teams"]["operator_chat_id"], "48:notes")

    def test_manual_review_flags_are_added_for_email_and_role(self) -> None:
        submissions = {submission["id"]: submission for submission in self.batch["submissions"]}

        self.assertFalse(any(flag.startswith("Manual review:") for flag in submissions["S1"]["flags"]))
        self.assertTrue(
            any("Work email is not from a UC domain (example.com)" in flag for flag in submissions["S2"]["flags"])
        )
        self.assertTrue(
            any("Contact email is not from a UC domain (gmail.com)" in flag for flag in submissions["S3"]["flags"])
        )
        self.assertTrue(any("Role is student or alumni (Student)" in flag for flag in submissions["S3"]["flags"]))
        self.assertEqual(submissions["S3"]["total"], 5)
        self.assertEqual(submissions["S3"]["ai"], "accept")

    def test_manual_review_role_and_email_variants(self) -> None:
        for role in ("Student", "student researcher", "Alumni", "Alumn", "Alumnus", "Alumna", "Alumnae"):
            with self.subTest(role=role):
                flags = manual_review_flags({"email": "person@ucsd.edu", "contact_email": "", "role": role})
                self.assertTrue(any("Role is student or alumni" in flag for flag in flags))

        self.assertEqual(
            manual_review_flags({"email": "person@health.ucsd.edu", "contact_email": "", "role": "Faculty"}),
            [],
        )
        for domain in ("berkeley.edu", "ucop.edu", "ucanr.edu", "lbl.gov", "llnl.gov", "lanl.gov", "people.lbl.gov"):
            with self.subTest(uc_domain=domain):
                self.assertEqual(
                    manual_review_flags({"email": f"person@{domain}", "contact_email": "", "role": "Faculty"}),
                    [],
                )
                self.assertEqual(
                    manual_review_flags(
                        {"email": "person@ucsd.edu", "contact_email": f"Person@{domain.upper()}", "role": "Faculty"}
                    ),
                    [],
                )
        self.assertTrue(
            any(
                "Work email is not from a UC domain (example.org)" in flag
                for flag in manual_review_flags(
                    {"email": "person@example.org", "contact_email": "", "role": "Faculty"}
                )
            )
        )
        self.assertTrue(
            any(
                "Contact email is not from a UC domain (gmail.com)" in flag
                for flag in manual_review_flags(
                    {"email": "person@ucsd.edu", "contact_email": "person@gmail.com", "role": "Faculty"}
                )
            )
        )

    def test_zero_criterion_is_flagged_without_changing_the_recommendation(self) -> None:
        submission = {
            "id": "Z1",
            "name": "Zero Example",
            "campus": "UC San Diego",
            "themes": [],
            "proposal": "Proposal text for the zero-criterion check.",
            "email": "person@ucsd.edu",
            "contact_email": "",
            "role": "Faculty",
        }
        scored = validate_scores([submission], planned_scores([score_entry("Z1", "Zero-led proposal", [2, 2, 0, 2, 2])]))["Z1"]

        self.assertEqual(scored["total"], 8)
        self.assertEqual(scored["ai"], "accept")
        self.assertEqual(
            [flag for flag in scored["flags"] if flag.startswith("Manual review:")],
            ["Manual review: Zero on Evidence and outcomes (assertion only, no evidence)."],
        )

    def test_zero_flags_cover_every_criterion_and_never_duplicate(self) -> None:
        submission = {
            "id": "Z1",
            "name": "Zero Example",
            "campus": "UC San Diego",
            "themes": [],
            "proposal": "Proposal text for the zero-criterion check.",
            "email": "person@ucsd.edu",
            "contact_email": "",
            "role": "Faculty",
        }
        criteria = {
            "Program and theme relevance": "no connection to the working group",
            "Approach or line of inquiry": "no usable method or argument",
            "Evidence and outcomes": "assertion only, no evidence",
            "Replicability and transferability": "no reusable component",
            "Stakes and responsible use": "risks and affected people absent",
        }

        for index, (criterion, label) in enumerate(criteria.items()):
            with self.subTest(criterion=criterion):
                scores = [2, 2, 2, 2, 2]
                scores[index] = 0
                entry = score_entry("Z1", "Zero-led proposal", scores)
                expected = f"Manual review: Zero on {criterion} ({label})."
                entry["flags"] = [expected]
                scored = validate_scores([submission], planned_scores([entry]))["Z1"]

                self.assertEqual([flag for flag in scored["flags"] if "Zero on" in flag], [expected])
                self.assertEqual(scored["total"], 8)
                self.assertEqual(scored["ai"], "accept")

    def test_shifted_rows_are_excluded_and_shown_on_the_page(self) -> None:
        path = self.home / "inbox" / "wg1" / "shifted.csv"
        base = {field: "" for field in FIELDS}
        good = dict(base)
        good.update(
            {
                "ID": "S9",
                "Completion time": "11/30/2026 8:00",
                "Survey (Optional): Campus": "UC Irvine",
                "Survey (Optional): Role": "Faculty",
                "Survey (Optional): Discipline or Unit": "Test Unit",
                "Proposal Submission, Required: Full Name": "Good Row",
                "Work Email": "good@uci.edu",
                "Proposal Submission: Which theme(s) connect with your proposed session?": "Public Health and Health Equity: Test",
                "Proposal Submission: Share your proposal. (600 words max)": "Problem\nA complete proposal body that parses cleanly.",
            }
        )
        shifted = dict(base)
        shifted.update(
            {
                "ID": "S8",
                "Completion time": "11/30/2026 8:05",
                "Survey (Optional): Campus": "UC Irvine",
                "Survey (Optional): Contact Email": "shifted@uci.edu",
                "Survey (Optional): Contact Full Name": "A title in the wrong column",
                "Proposal Submission: Which theme(s) connect with your proposed session?": "AI and Patient Care: Test",
                "Proposal Submission: Share your proposal. (600 words max)": "Problem\nA proposal whose name column is empty after a shifted export.",
            }
        )
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerow(good)
            writer.writerow(shifted)

        submissions, meta = load_submissions(path, "wg1")

        self.assertEqual([submission["id"] for submission in submissions], ["S9"])
        self.assertEqual(meta["excluded"], [{"row": "3", "id": "S8", "reason": "submitter name missing"}])
        page = render_review_page("wg1", [], "fingerprint", meta["excluded"])
        self.assertIn("Not included from this CSV export.", page)
        self.assertIn("submitter name missing", page)

    def test_prior_reviewed_rows_are_skipped_from_the_review_batch(self) -> None:
        history = wg_dir(self.home, "wg1") / "history" / "20261201T000000Z-test"
        history.mkdir(parents=True)
        shutil.copy2(wg_dir(self.home, "wg1") / "batch.json", history / "batch.json")

        with self.csv_path.open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
        new_row = dict(rows[0])
        new_row.update(
            {
                "ID": "S4",
                "Proposal Submission, Required: Full Name": "Dee Example",
                "Work Email": "dee@ucsd.edu",
                "Survey (Optional): Contact Email": "dee@ucsd.edu",
                "Proposal Submission: Share your proposal. (600 words max)": "Problem\nA genuinely new proposal with evidence and a clear limit.",
            }
        )
        with self.csv_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows([*rows, new_row])
        write_json_atomic(
            self.scores_path,
            planned_scores(
                [
                    score_entry("S1", "Strong test proposal", [2, 2, 2, 2, 2]),
                    score_entry("S2", "Thin test proposal", [0, 0, 0, 0, 1]),
                    score_entry("S3", "Modest test proposal", [1, 1, 1, 1, 1]),
                    score_entry("S4", "New test proposal", [2, 2, 1, 2, 2]),
                ]
            ),
        )

        manifest = prepare_review(self.home, "wg1", self.csv_path, self.scores_path, False)
        batch = load_json(wg_dir(self.home, "wg1") / "batch.json", {})

        self.assertEqual([item["id"] for item in batch["submissions"]], ["S4"])
        self.assertEqual([item["id"] for item in batch["carried_over"]], ["S1", "S2", "S3"])
        self.assertTrue(list((wg_dir(self.home, "wg1") / "history").glob("*/unreviewed.json")))
        self.assertIn("1 new submissions", manifest["teams"]["message"])
        self.assertIn("3 previously reviewed submissions were skipped", manifest["teams"]["message"])
        page = (wg_dir(self.home, "wg1") / "review.html").read_text(encoding="utf-8")
        self.assertIn("already reviewed in a prior batch", page)

    def make_state_remote(self) -> Path:
        base = Path(self.temp.name)
        seed = base / "state-seed"
        seed.mkdir()
        subprocess.run(["git", "init", "-b", "main", str(seed)], check=True, capture_output=True)
        (seed / "README.md").write_text("# CFP review state\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(seed), "add", "-A"], check=True, capture_output=True)
        subprocess.run(
            [
                "git",
                "-C",
                str(seed),
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.com",
                "commit",
                "-m",
                "Initial state",
            ],
            check=True,
            capture_output=True,
        )
        remote = base / "state.git"
        subprocess.run(["git", "clone", "--bare", str(seed), str(remote)], check=True, capture_output=True)
        return remote

    def test_shared_batch_is_adopted_and_decisions_propagate(self) -> None:
        remote = self.make_state_remote()
        cfp_sync.configure(self.home, str(remote), "Zach", "main", str(self.home / "shared"))
        published = cfp_sync.publish(self.home, "Publish initial batch")
        self.assertTrue(published["ok"], published)

        second_home = Path(self.temp.name) / "mila-home"
        init_config(second_home)
        cfp_sync.configure(second_home, str(remote), "Mila", "main", str(second_home / "shared"))
        shared = cfp_sync.adopt_batch(second_home, "wg1", self.csv_path)

        self.assertIsNotNone(shared)
        self.assertEqual(shared["manifest_hash"], self.manifest["manifest_hash"])
        second_batch = load_json(wg_dir(second_home, "wg1") / "batch.json", {})
        self.assertEqual(second_batch["batch_fingerprint"], self.batch["batch_fingerprint"])

        store = DecisionStore(wg_dir(second_home, "wg1"))
        store.update(
            {
                "submission_id": "S1",
                "decision": "accept",
                "note": "Reviewed on the second device",
                "batch_fingerprint": second_batch["batch_fingerprint"],
            }
        )
        self.assertTrue(cfp_sync.publish(second_home, "Second-device decision")["ok"])
        self.assertTrue(cfp_sync.pull(self.home)["ok"])
        decisions = load_json(wg_dir(self.home, "wg1") / "decisions.json", {})
        self.assertEqual(decisions["S1"]["decision"], "accept")
        self.assertEqual(decisions["S1"]["note"], "Reviewed on the second device")

    def test_divergent_shared_decisions_are_blocked_as_a_conflict(self) -> None:
        remote = self.make_state_remote()
        cfp_sync.configure(self.home, str(remote), "Zach", "main", str(self.home / "shared"))
        self.assertTrue(cfp_sync.publish(self.home, "Publish initial batch")["ok"])
        second_home = Path(self.temp.name) / "mila-home"
        init_config(second_home)
        cfp_sync.configure(second_home, str(remote), "Mila", "main", str(second_home / "shared"))
        self.assertIsNotNone(cfp_sync.adopt_batch(second_home, "wg1", self.csv_path))

        first_store = DecisionStore(wg_dir(self.home, "wg1"))
        first_store.update(
            {
                "submission_id": "S1",
                "decision": "accept",
                "note": "",
                "batch_fingerprint": self.batch["batch_fingerprint"],
            }
        )
        self.assertTrue(cfp_sync.publish(self.home, "First decision")["ok"])

        second_store = DecisionStore(wg_dir(second_home, "wg1"))
        cfp_sync.pull(second_home)
        second_store.update(
            {
                "submission_id": "S1",
                "decision": "reject",
                "note": "",
                "batch_fingerprint": self.batch["batch_fingerprint"],
            }
        )
        self.assertTrue(cfp_sync.publish(second_home, "Second decision")["ok"])
        self.assertTrue(cfp_sync.pull(self.home)["ok"])

        conflicts = cfp_sync.read_conflicts(self.home, "wg1")
        self.assertTrue(any(item.get("submission_id") == "S1" for item in conflicts))
        with self.assertRaises(ValueError):
            prepare_package(self.home, "wg1")

    def test_run_week_adopts_the_shared_batch_without_rescoring(self) -> None:
        remote = self.make_state_remote()
        cfp_sync.configure(self.home, str(remote), "Zach", "main", str(self.home / "shared"))
        self.assertTrue(cfp_sync.publish(self.home, "Publish initial batch")["ok"])

        second_home = Path(self.temp.name) / "mila-home"
        init_config(second_home)
        cfp_sync.configure(second_home, str(remote), "Mila", "main", str(second_home / "shared"))
        shutil.copy2(self.csv_path, second_home / "inbox" / "wg1" / "wg1.csv")

        report = run_week(second_home, ["wg1"], False)
        result = report["working_groups"]["wg1"]

        self.assertTrue(result.get("shared"))
        self.assertEqual(result["phase"], "awaiting_review")
        self.assertEqual(result["review_manifest_hash"], self.manifest["manifest_hash"])
        self.assertEqual(result["submission_count"], 3)

    def test_review_and_operator_notices_sync_without_duplicate_sends(self) -> None:
        remote = self.make_state_remote()
        cfp_sync.configure(self.home, str(remote), "Zach", "main", str(self.home / "shared"))
        self.assertTrue(cfp_sync.publish(self.home, "Publish initial batch")["ok"])

        second_home = Path(self.temp.name) / "mila-home"
        init_config(second_home)
        cfp_sync.configure(
            second_home,
            str(remote),
            "Mila",
            "main",
            str(second_home / "shared"),
            watcher=False,
        )
        self.assertIsNotNone(cfp_sync.adopt_batch(second_home, "wg1", None))
        imported_review = review_notice_status(second_home, "wg1")
        self.assertFalse(imported_review["pending"])
        self.assertTrue(imported_review["owned_elsewhere"])

        self.decide_all()
        manifest = prepare_package(self.home, "wg1")
        create_operator_notice(self.home, "wg1", manifest["manifest_hash"], "Mila")
        self.assertTrue(cfp_sync.publish(self.home, "Publish operator notice")["ok"])
        self.assertTrue(cfp_sync.pull(second_home)["ok"])
        self.assertTrue(operator_notice_status(second_home, "wg1")["pending"])

    def test_run_week_adopts_shared_batch_without_a_local_csv(self) -> None:
        remote = self.make_state_remote()
        cfp_sync.configure(self.home, str(remote), "Zach", "main", str(self.home / "shared"))
        self.assertTrue(cfp_sync.publish(self.home, "Publish initial batch")["ok"])

        second_home = Path(self.temp.name) / "mila-home"
        init_config(second_home)
        cfp_sync.configure(
            second_home,
            str(remote),
            "Mila",
            "main",
            str(second_home / "shared"),
            watcher=False,
        )
        self.assertEqual(list((second_home / "inbox" / "wg1").glob("*.csv")), [])

        report = run_week(second_home, ["wg1"], False)
        result = report["working_groups"]["wg1"]

        self.assertTrue(result.get("shared"))
        self.assertEqual(result["phase"], "awaiting_review")
        self.assertEqual(result["review_manifest_hash"], self.manifest["manifest_hash"])
        self.assertEqual(result["submission_count"], 3)
        self.assertEqual(list((second_home / "inbox" / "wg1").glob("*.csv")), [])

    def test_adopt_batch_replaces_a_finished_local_batch(self) -> None:
        remote = self.make_state_remote()
        cfp_sync.configure(self.home, str(remote), "Zach", "main", str(self.home / "shared"))
        self.assertTrue(cfp_sync.publish(self.home, "Publish initial batch")["ok"])

        second_home = Path(self.temp.name) / "mila-home"
        init_config(second_home)
        cfp_sync.configure(second_home, str(remote), "Mila", "main", str(second_home / "shared"))
        stale = wg_dir(second_home, "wg1")
        stale.mkdir(parents=True, exist_ok=True)
        write_json_atomic(stale / "batch.json", {"batch_fingerprint": "stale-batch"})

        manifest = cfp_sync.adopt_batch(second_home, "wg1", allow_replace=True)

        self.assertIsNotNone(manifest)
        self.assertEqual(manifest["manifest_hash"], self.manifest["manifest_hash"])
        self.assertEqual(cfp_sync.batch_origin(second_home, "wg1"), "shared")
        self.assertEqual(len(list((stale / "history").glob("*/batch.json"))), 1)

    def test_status_surfaces_review_link_and_watcher_owner(self) -> None:
        report = status(self.home, "wg1")
        group = report["working_groups"]["wg1"]
        self.assertEqual(group["review_url"], self.manifest["review_url"])
        self.assertEqual(group["review_manifest_hash"], self.manifest["manifest_hash"])
        self.assertEqual(group["batch_origin"], "local")
        self.assertEqual(report["watcher"]["role"], "package")
        self.assertEqual(report["watcher"]["status"], "not_started")

    def test_review_only_device_serves_pages_but_never_claims_packages(self) -> None:
        remote = self.make_state_remote()
        cfp_sync.configure(self.home, str(remote), "Zach", "main", str(self.home / "shared"))
        self.assertTrue(cfp_sync.publish(self.home, "Publish initial batch")["ok"])

        second_home = Path(self.temp.name) / "mila-home"
        init_config(second_home)
        cfp_sync.configure(
            second_home,
            str(remote),
            "Mila",
            "main",
            str(second_home / "shared"),
            watcher=False,
        )

        self.assertEqual(watcher_role(second_home), "review-only")
        self.assertEqual(cfp_sync.status(second_home)["watcher_role"], "review-only")
        self.assertIsNotNone(cfp_sync.adopt_batch(second_home, "wg1", self.csv_path))

        self.decide_all()
        app = self.review_app()
        generated = app.generate()
        app.approve(generated["manifest_hash"], "Reviewer (review page)", "Approved from the review-only device.")
        self.assertTrue(cfp_sync.publish(self.home, "Package approval")["ok"])
        self.assertTrue(cfp_sync.pull(second_home)["ok"])

        approval = load_json(wg_dir(second_home, "wg1") / "package" / "approval.json", {})
        self.assertEqual(approval.get("manifest_hash"), generated["manifest_hash"])
        self.assertEqual(scan(second_home)["count"], 0)
        self.assertFalse(notify(second_home, "wg1", generated["manifest_hash"]))
        with self.assertRaisesRegex(ValueError, "review-only"):
            register(second_home, "thread-1", "schedule-1")
        with self.assertRaisesRegex(ValueError, "review-only"):
            claim(second_home, "wg1", "watcher-a")

    def test_user_facing_skill_surface_uses_only_harness_actions(self) -> None:
        docs = [
            SKILL_ROOT / "SKILL.md",
            SKILL_ROOT / "README.md",
            SKILL_ROOT / "INSTALL.md",
            SKILL_ROOT / "agents" / "openai.yaml",
            *sorted((SKILL_ROOT / "references").glob("*.md")),
        ]
        combined = "\n".join(path.read_text(encoding="utf-8") for path in docs)

        for forbidden in (
            "python3",
            "python ",
            "scripts/",
            "cfp_review.py",
            "--home",
            "$CFP_HOME",
            "run-week",
            "--new-batch",
            "prepare-review",
            "prepare-package",
            "serve --all",
            "```bash",
        ):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, combined)

        for prompt in (
            "$cfp-working-group-review Review this week",
            "$cfp-working-group-review Finish",
            "$cfp-working-group-review Watch",
            "$cfp-working-group-review Status",
            "$cfp-working-group-review Fix",
            "$cfp-working-group-review Start over",
            "$cfp-working-group-review Help",
        ):
            with self.subTest(prompt=prompt):
                self.assertIn(prompt, combined)

        interface = (SKILL_ROOT / "agents" / "openai.yaml").read_text(encoding="utf-8")
        short_description = interface.split('short_description: "', 1)[1].split('"', 1)[0]
        self.assertGreaterEqual(len(short_description), 25)
        self.assertLessEqual(len(short_description), 64)
        self.assertIn("no terminal steps", interface)

    def test_missing_scores_block_review(self) -> None:
        bad = json.loads(self.scores_path.read_text(encoding="utf-8"))
        bad["submissions"] = bad["submissions"][:2]
        write_json_atomic(self.scores_path, bad)
        with self.assertRaisesRegex(ValueError, "missing for"):
            prepare_review(self.home, "wg1", self.csv_path, self.scores_path, True)

    def test_package_requires_every_review(self) -> None:
        with self.assertRaisesRegex(ValueError, "Every submission must be reviewed"):
            prepare_package(self.home, "wg1")
        DecisionStore(wg_dir(self.home, "wg1")).update(
            {
                "submission_id": "S1",
                "decision": "accept",
                "note": "",
                "batch_fingerprint": self.batch["batch_fingerprint"],
            }
        )
        with self.assertRaisesRegex(ValueError, "S2, S3"):
            prepare_package(self.home, "wg1")

    def test_review_manifest_stays_stable_during_review(self) -> None:
        DecisionStore(wg_dir(self.home, "wg1")).update(
            {
                "submission_id": "S1",
                "decision": "accept",
                "note": "A note",
                "batch_fingerprint": self.batch["batch_fingerprint"],
            }
        )
        rebuilt = prepare_review(self.home, "wg1", self.csv_path, self.scores_path, False)
        self.assertEqual(rebuilt["manifest_hash"], self.manifest["manifest_hash"])
        self.assertEqual(rebuilt["review_url"], self.manifest["review_url"])
        page = (wg_dir(self.home, "wg1") / "review.html").read_text(encoding="utf-8")
        self.assertEqual(page.count('aria-pressed="false"'), 6)

    def test_only_accepted_submissions_get_docs(self) -> None:
        self.decide_all()
        manifest = self.approve_package()
        docs = {doc["submission_id"]: doc for doc in manifest["documents"]}
        self.assertEqual(set(docs), {"S1", "S3"})
        self.assertFalse((wg_dir(self.home, "wg1") / "package" / "docs" / "S2.html").exists())
        s3_doc = (wg_dir(self.home, "wg1") / "package" / "docs" / "S3.html").read_text(encoding="utf-8")
        self.assertIn("Manual review: Contact email is not from a UC domain (gmail.com).", s3_doc)
        self.assertIn("Manual review: Role is student or alumni (Student).", s3_doc)
        self.assertIn("Contact email", s3_doc)
        release_envelope = release(self.home, "wg1", "package")
        self.assertEqual({item["submission_id"] for item in release_envelope["pending_documents"]}, {"S1", "S3"})
        self.assertFalse(release_envelope["ready_for_message"])
        with self.assertRaisesRegex(ValueError, "Record every created Google Doc"):
            record_message(self.home, "wg1", "package", "message-too-early")

        for sid in ("S1", "S3"):
            record_doc(self.home, "wg1", sid, f"doc-{sid}", f"https://docs.google.com/document/d/doc-{sid}", docs[sid]["doc_title"])
        release_envelope = release(self.home, "wg1", "package")
        self.assertTrue(release_envelope["ready_for_message"])
        record_message(self.home, "wg1", "package", "message-1")
        self.assertTrue(release(self.home, "wg1", "package")["already_released"])

    def test_all_rejected_submissions_are_a_no_action_package(self) -> None:
        store = DecisionStore(wg_dir(self.home, "wg1"))
        for sid in ("S1", "S2", "S3"):
            store.update(
                {
                    "submission_id": sid,
                    "decision": "reject",
                    "note": "",
                    "batch_fingerprint": self.batch["batch_fingerprint"],
                }
            )
        self.review_app().generate()
        manifest = load_json(wg_dir(self.home, "wg1") / "package" / "manifest.json", {})
        self.assertTrue(manifest["no_action"])
        self.assertEqual(manifest["documents"], [])
        self.assertEqual(manifest["actions"], [])
        self.assertFalse((wg_dir(self.home, "wg1") / "package" / "docs" / "S1.html").exists())
        released = release(self.home, "wg1", "package")
        self.assertTrue(released["no_action"])
        self.assertTrue(status(self.home, "wg1")["working_groups"]["wg1"]["complete"])
        report = run_week(self.home, ["wg1"], False)
        self.assertEqual(report["working_groups"]["wg1"]["phase"], "no_action")

    def test_run_week_resumes_from_scoring_to_review_to_package(self) -> None:
        report = run_week(self.home, ["wg1"], False)
        self.assertEqual(report["working_groups"]["wg1"]["phase"], "awaiting_review")
        self.decide_all()
        report = run_week(self.home, ["wg1"], False)
        state = report["working_groups"]["wg1"]
        self.assertEqual(state["phase"], "ready_to_generate")
        self.assertEqual(state["accepted_submission_count"], 2)
        app = self.review_app()
        generated = app.generate()
        self.assertEqual(generated["phase"], "requested")
        approved = app.approve(generated["manifest_hash"], "Reviewer (review page)", "Approved in the review page.")
        self.assertEqual(approved["phase"], "approved")
        state = run_week(self.home, ["wg1"], False)["working_groups"]["wg1"]
        self.assertEqual(state["phase"], "package_approved")

    def test_release_requires_exact_approval_and_stale_hash_fails(self) -> None:
        self.decide_all()
        manifest = prepare_package(self.home, "wg1")
        with self.assertRaisesRegex(ValueError, "No recorded package approval"):
            release(self.home, "wg1", "package")
        with self.assertRaisesRegex(ValueError, "does not match"):
            approve(self.home, "wg1", "package", "0" * 64, "Zach", "")
        approve(self.home, "wg1", "package", manifest["manifest_hash"], "Zach", "")
        config = load_json(self.home / "config.json", {})
        config["teams"]["review_chat_id"] = "48:different"
        write_json_atomic(self.home / "config.json", config)
        changed = prepare_package(self.home, "wg1")
        self.assertNotEqual(changed["manifest_hash"], manifest["manifest_hash"])
        with self.assertRaisesRegex(ValueError, "No recorded package approval"):
            release(self.home, "wg1", "package")

    def test_decisions_lock_after_package_approval(self) -> None:
        self.decide_all()
        self.approve_package()
        store = DecisionStore(wg_dir(self.home, "wg1"))
        with self.assertRaises(PermissionError):
            store.update(
                {
                    "submission_id": "S1",
                    "decision": "reject",
                    "note": "",
                    "batch_fingerprint": self.batch["batch_fingerprint"],
                }
            )

    def test_note_edit_does_not_change_review_time(self) -> None:
        store = DecisionStore(wg_dir(self.home, "wg1"))
        first = store.update(
            {
                "submission_id": "S1",
                "decision": "accept",
                "note": "First note",
                "batch_fingerprint": self.batch["batch_fingerprint"],
            }
        )
        second = store.update(
            {
                "submission_id": "S1",
                "decision": "accept",
                "note": "Revised note",
                "batch_fingerprint": self.batch["batch_fingerprint"],
            }
        )
        self.assertEqual(first["reviewed_at"], second["reviewed_at"])

    def test_review_http_token_and_save(self) -> None:
        app = ReviewApplication(
            "wg1",
            wg_dir(self.home, "wg1"),
            self.batch["review_token"],
            self.batch["batch_fingerprint"],
            self.batch["submissions"],
            SKILL_ROOT / "assets" / "review.css",
        )
        second = ReviewApplication(
            "wg2",
            wg_dir(self.home, "wg2"),
            "second-token",
            self.batch["batch_fingerprint"],
            self.batch["submissions"],
            SKILL_ROOT / "assets" / "review.css",
        )
        try:
            server = ReviewHTTPServer(("127.0.0.1", 0), ReviewHub([app, second]))
        except PermissionError:
            self.skipTest("The current sandbox does not allow binding a local test server.")
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        port = server.server_address[1]
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
            conn.request("GET", "/r/wrong/")
            self.assertEqual(conn.getresponse().status, 404)
            conn.request("GET", f"/r/{self.batch['review_token']}/")
            response = conn.getresponse()
            self.assertEqual(response.status, 200)
            self.assertIn("Submission review", response.read().decode("utf-8"))
            conn.request("GET", "/r/second-token/")
            response = conn.getresponse()
            self.assertEqual(response.status, 200)
            self.assertIn("Submission review", response.read().decode("utf-8"))
            conn.request(
                "POST",
                f"/r/{self.batch['review_token']}/api/decision",
                body=json.dumps(
                    {
                        "submission_id": "S1",
                        "decision": "accept",
                        "note": "HTTP test",
                        "batch_fingerprint": self.batch["batch_fingerprint"],
                    }
                ),
                headers={"Content-Type": "application/json"},
            )
            response = conn.getresponse()
            self.assertEqual(response.status, 200)
            self.assertEqual(json.loads(response.read())["record"]["decision"], "accept")
            conn.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_review_http_generate_and_approve(self) -> None:
        self.decide_all()
        app = self.review_app()
        try:
            server = ReviewHTTPServer(("127.0.0.1", 0), app)
        except PermissionError:
            self.skipTest("The current sandbox does not allow binding a local test server.")
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        port = server.server_address[1]
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request(
                "POST",
                f"/r/{self.batch['review_token']}/api/generate",
                body=json.dumps({"batch_fingerprint": self.batch["batch_fingerprint"]}),
                headers={"Content-Type": "application/json"},
            )
            response = conn.getresponse()
            payload = json.loads(response.read())
            self.assertEqual(response.status, 200, payload)
            self.assertEqual(payload["package"]["phase"], "requested")
            manifest_hash = payload["package"]["manifest_hash"]
            conn.request(
                "POST",
                f"/r/{self.batch['review_token']}/api/package-approve",
                body=json.dumps(
                    {
                        "batch_fingerprint": self.batch["batch_fingerprint"],
                        "manifest_hash": manifest_hash,
                    }
                ),
                headers={"Content-Type": "application/json"},
            )
            response = conn.getresponse()
            payload = json.loads(response.read())
            self.assertEqual(response.status, 200, payload)
            self.assertEqual(payload["package"]["phase"], "approved")
            conn.request("GET", f"/r/{self.batch['review_token']}/api/package-state")
            response = conn.getresponse()
            state = json.loads(response.read())["package"]
            self.assertEqual(state["phase"], "approved")
            self.assertTrue(state["locked"])
            conn.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_review_hub_routes_each_working_group_by_token(self) -> None:
        app = ReviewApplication(
            "wg1",
            wg_dir(self.home, "wg1"),
            self.batch["review_token"],
            self.batch["batch_fingerprint"],
            self.batch["submissions"],
            SKILL_ROOT / "assets" / "review.css",
        )
        second = ReviewApplication(
            "wg2",
            wg_dir(self.home, "wg2"),
            "second-token",
            self.batch["batch_fingerprint"],
            self.batch["submissions"],
            SKILL_ROOT / "assets" / "review.css",
        )
        hub = ReviewHub([app, second])
        self.assertIs(hub.app_for_token(self.batch["review_token"]), app)
        self.assertIs(hub.app_for_token("second-token"), second)
        self.assertIsNone(hub.app_for_token("wrong-token"))

    def test_page_generation_requires_every_review(self) -> None:
        with self.assertRaisesRegex(ValueError, "Every submission must be reviewed"):
            self.review_app().generate()

    def test_page_generation_stages_locks_and_cancels(self) -> None:
        self.decide_all()
        app = self.review_app()
        generated = app.generate()
        self.assertEqual(generated["phase"], "requested")
        self.assertEqual(generated["accepted"], 2)
        self.assertTrue(generated["locked"])
        with self.assertRaises(PermissionError):
            DecisionStore(wg_dir(self.home, "wg1")).update(
                {
                    "submission_id": "S1",
                    "decision": "reject",
                    "note": "",
                    "batch_fingerprint": self.batch["batch_fingerprint"],
                }
            )
        cancelled = app.cancel()
        self.assertEqual(cancelled["phase"], "ready")
        self.assertFalse(cancelled["locked"])
        DecisionStore(wg_dir(self.home, "wg1")).update(
            {
                "submission_id": "S1",
                "decision": "reject",
                "note": "",
                "batch_fingerprint": self.batch["batch_fingerprint"],
            }
        )

    def test_page_approval_is_bound_to_the_prepared_manifest(self) -> None:
        self.decide_all()
        app = self.review_app()
        generated = app.generate()
        with self.assertRaisesRegex(ValueError, "does not match"):
            app.approve("0" * 64, "Reviewer (review page)", "")
        approved = app.approve(generated["manifest_hash"], "Reviewer (review page)", "Approved in the review page.")
        self.assertEqual(approved["phase"], "approved")
        approval = load_json(wg_dir(self.home, "wg1") / "package" / "approval.json", {})
        self.assertEqual(approval["manifest_hash"], generated["manifest_hash"])
        self.assertEqual(approval["approved_by"], "Reviewer (review page)")

    def test_page_generation_supports_no_action(self) -> None:
        store = DecisionStore(wg_dir(self.home, "wg1"))
        for sid in ("S1", "S2", "S3"):
            store.update(
                {
                    "submission_id": sid,
                    "decision": "reject",
                    "note": "",
                    "batch_fingerprint": self.batch["batch_fingerprint"],
                }
            )
        generated = self.review_app().generate()
        self.assertEqual(generated["phase"], "no_action")
        self.assertTrue(generated["no_action"])
        self.assertFalse((wg_dir(self.home, "wg1") / "package" / "approval.json").exists())

    def test_review_page_has_package_generation_bar(self) -> None:
        page = self.review_app().page()
        self.assertIn('id="packageBar"', page)
        self.assertIn('id="generateButton"', page)
        self.assertIn("Generate submission documents", page)
        self.assertIn("Output/WG1. AI and Health", page)
        self.assertIn('id="package-data"', page)

    def test_model_plan_pins_scoring_and_formatting_types(self) -> None:
        plan = default_plan()
        self.assertEqual(plan["roles"]["scoring"]["model"], "api-glm-5.3")
        self.assertEqual(plan["roles"]["scoring"]["options"], {"reasoningEffort": "high"})
        self.assertEqual(plan["roles"]["formatting"]["model"], "api-glm-5.3-flash")
        self.assertFalse(plan["roles"]["scoring"]["equivalent"])
        self.assertFalse(plan["roles"]["formatting"]["equivalent"])

    def test_model_plan_uses_registered_equivalent_only_when_needed(self) -> None:
        capabilities = {
            "providers": [
                {
                    "providerInstanceId": "codex_frontier",
                    "models": [
                        {
                            "id": "gpt-6.1-sol",
                            "options": [
                                {
                                    "id": "reasoningEffort",
                                    "values": ["low", "medium", "high", "xhigh", "max", "ultra"],
                                }
                            ],
                        }
                    ],
                },
                {
                    "providerInstanceId": "codex",
                    "models": [
                        {
                            "id": "api-glm-5.3-flash",
                            "options": [{"id": "reasoningEffort", "values": ["low", "high", "xhigh"]}],
                        }
                    ],
                },
            ]
        }
        plan = resolve_plan(capabilities)
        self.assertEqual(plan["roles"]["scoring"]["model"], "gpt-6.1-sol")
        self.assertTrue(plan["roles"]["scoring"]["equivalent"])
        self.assertEqual(plan["roles"]["formatting"]["model"], "api-glm-5.3-flash")

    def test_model_plan_blocks_when_a_required_type_is_missing(self) -> None:
        with self.assertRaisesRegex(ValueError, "unavailable"):
            resolve_plan({"providers": []})

    def test_scores_require_a_recorded_model_plan(self) -> None:
        raw = {"submissions": [score_entry("S1", "No plan", [1, 1, 1, 1, 1])]}
        with self.assertRaisesRegex(ValueError, "no _meta model plan"):
            validate_scores([{"id": "S1", "name": "A", "email": "a@ucsd.edu", "contact_email": "", "role": "Faculty"}], raw)

    def test_scores_reject_a_different_model_plan(self) -> None:
        capabilities = {
            "providers": [
                {
                    "providerInstanceId": "codex",
                    "models": [
                        {
                            "id": "api-glm-5.3-flash",
                            "options": [{"id": "reasoningEffort", "values": ["low", "high", "xhigh"]}],
                        },
                    ],
                },
                {
                    "providerInstanceId": "codex_frontier",
                    "models": [
                        {
                            "id": "gpt-6.1-sol",
                            "options": [
                                {"id": "reasoningEffort", "values": ["low", "medium", "high", "xhigh", "max", "ultra"]}
                            ],
                        }
                    ],
                },
            ]
        }
        other_plan = resolve_plan(capabilities)
        raw = planned_scores([score_entry("S1", "Plan mismatch", [1, 1, 1, 1, 1])])
        raw["_meta"]["model_plan"] = other_plan
        raw["_meta"]["model_plan_hash"] = other_plan["plan_hash"]
        submission = {"id": "S1", "name": "A", "email": "a@ucsd.edu", "contact_email": "", "role": "Faculty"}
        self.assertNotEqual(other_plan["plan_hash"], default_plan()["plan_hash"])
        with self.assertRaisesRegex(ValueError, "different model plan"):
            validate_scores([submission], raw, expected_plan=default_plan())

    def test_record_model_plan_writes_the_private_score_metadata(self) -> None:
        metadata = record_model_plan(self.home, "wg1", DEFAULT_CAPABILITIES)
        self.assertTrue(metadata["ok"])
        scores = load_json(self.scores_path, {})
        self.assertEqual(scores["_meta"]["model_plan_hash"], default_plan()["plan_hash"])
        self.assertEqual(scores["_meta"]["model_plan"], default_plan())
        self.assertEqual(metadata["delegation_targets"]["scoring"]["model"], "api-glm-5.3")

    def test_watcher_claims_only_one_approved_package_and_waits_for_receipts(self) -> None:
        self.decide_all()
        app = self.review_app()
        generated = app.generate()
        app.approve(generated["manifest_hash"], "Reviewer (review page)", "Approved in the review page.")

        pending = scan(self.home)
        self.assertEqual(pending["count"], 1)
        self.assertEqual(pending["pending"][0]["documents_pending"], 2)
        self.assertTrue(claim(self.home, "wg1", "watcher-a"))
        self.assertFalse(claim(self.home, "wg1", "watcher-b"))
        with self.assertRaisesRegex(ValueError, "still pending"):
            mark_done(self.home, "wg1", "watcher-a")

        manifest = load_json(wg_dir(self.home, "wg1") / "package" / "manifest.json", {})
        for document in manifest["documents"]:
            record_doc(
                self.home,
                "wg1",
                document["submission_id"],
                f"doc-{document['submission_id']}",
                f"https://docs.google.com/document/d/doc-{document['submission_id']}",
                document["doc_title"],
            )
        record_message(self.home, "wg1", "package", "message-watcher")
        mark_done(self.home, "wg1", "watcher-a")
        self.assertEqual(scan(self.home)["count"], 0)
        self.assertTrue(status(self.home, "wg1")["working_groups"]["wg1"]["complete"])


if __name__ == "__main__":
    unittest.main()
