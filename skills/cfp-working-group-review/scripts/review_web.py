#!/usr/bin/env python3
"""Render and serve the local CFP review page with locked decision storage."""

from __future__ import annotations

import fcntl
import html
import json
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

from cfp_data import (
    load_json,
    review_progress,
    review_record_complete,
    utc_now,
    validation_label,
    wg_meta,
    write_json_atomic,
)


MAX_BODY = 50_000


def escape(value: Any) -> str:
    return html.escape(str(value), quote=True)


def decision_copy(record: dict[str, Any], submission: dict[str, Any]) -> str:
    decision = str(record.get("decision", ""))
    if decision not in {"accept", "reject"}:
        return "Awaiting review"
    return validation_label(decision, str(submission["ai"]))


def help_copy(record: dict[str, Any], submission: dict[str, Any]) -> str:
    decision = str(record.get("decision", ""))
    if decision == "accept":
        return "Accepted for the working group package."
    if decision == "reject":
        return "Excluded from the working group package."
    return f"AI recommends {'Accept' if submission['ai'] == 'accept' else 'Reject'} at {submission['total']} / 10."


def render_card(submission: dict[str, Any], record: dict[str, Any]) -> str:
    submission_id = escape(submission["id"])
    note_id = f"note-{submission_id}"
    ai = str(submission["ai"])
    total = int(submission["total"])
    wg_code = escape(submission["wg_code"])
    themes = "".join(f'<span class="theme">{escape(theme)}</span>' for theme in submission["themes"])
    themes = themes or '<span class="theme">Not provided</span>'
    bars = "".join(
        f'<span class="{"filled" if int(item["score"]) == 2 else "partial" if int(item["score"]) == 1 else ""}"></span>'
        for item in submission["scores"]
    )
    criteria = "".join(
        f'''
              <div class="criterion">
                <div class="criterion-score{' is-' + str(item["score"]) if int(item["score"]) < 2 else ""}" aria-label="{item["score"]} out of 2">{item["score"]}</div>
                <div><h4>{escape(item["criterion"])}</h4><p>{escape(item["rationale"])}</p></div>
              </div>'''
        for item in submission["scores"]
    )
    flags = "".join(
        f'<span class="review-flag{" review-flag-manual" if str(flag).startswith("Manual review:") else ""}">{escape(flag)}</span>'
        for flag in submission["flags"]
    )
    flags = flags or '<span class="review-flag">No flags recorded</span>'
    decision = str(record.get("decision", ""))
    state_copy = escape(decision_copy(record, submission))
    state_class = f' is-{decision}' if decision in {"accept", "reject"} else ""
    manual_review = any(str(flag).startswith("Manual review:") for flag in submission["flags"])
    return f'''
        <article class="submission" id="submission-{submission_id}" data-ai="{ai}" data-submission-id="{submission_id}" data-decision="{escape(decision)}">
          <div class="submission-main">
            <header class="submission-header">
              <div>
                <div class="submission-number">{wg_code} <span aria-hidden="true">&middot;</span> Submission {submission_id}</div>
                <h2>{escape(submission["title"])}</h2>
                <p class="subtitle">{escape(submission["subtitle"])}</p>
              </div>
              <div class="status-stack">
                {f'<span class="flag flag-manual">Manual review</span>' if manual_review else ''}
                <span class="flag flag-{ai}">AI {("accepts" if ai == "accept" else "rejects")}</span>
                <span class="score-badge">{total} / 10</span>
              </div>
            </header>

            <dl class="meta-grid">
              <div><dt>Submitter</dt><dd>{escape(submission["name"])}</dd></div>
              <div><dt>Campus</dt><dd>{escape(submission["campus"])}</dd></div>
              <div><dt>Role</dt><dd>{escape(submission["role"])}</dd></div>
              <div><dt>Discipline</dt><dd>{escape(submission["discipline"])}</dd></div>
              <div><dt>Work email</dt><dd>{escape(submission["email"])}</dd></div>
              <div><dt>Contact email</dt><dd>{escape(submission.get("contact_email", "Not provided"))}</dd></div>
              <div><dt>Submitted</dt><dd>{escape(submission["submitted"])}</dd></div>
            </dl>

            <div class="theme-block">
              <p class="block-label">Declared themes</p>
              <div class="theme-list">{themes}</div>
            </div>

            <div class="proposal-wrap">
              <details class="proposal">
                <summary>Read full proposal <span>{len(str(submission["proposal"])):,} characters</span></summary>
                <div class="proposal-body">
                  {render_proposal(str(submission["proposal"]))}
                </div>
              </details>
            </div>

            <div class="review-note">
              <label class="note-label" for="{note_id}">Review note <span>Optional</span></label>
              <textarea id="{note_id}" data-note-for="{submission_id}" maxlength="5000" placeholder="Add context for an override or a note for the package.">{escape(record.get("note", ""))}</textarea>
              <p class="note-help" data-note-state-for="{submission_id}" aria-live="polite"></p>
            </div>
          </div>

          <aside class="review-panel" aria-label="AI triage and decision for {escape(submission["name"])}">
            <section class="panel-section">
              <div class="panel-head">
                <div>
                  <div class="eyebrow">AI screening</div>
                  <h3 class="{'is-reject' if ai == 'reject' else ''}">{'Accept' if ai == 'accept' else 'Reject'}</h3>
                </div>
                <div class="big-score">{total}<span> / 10</span></div>
              </div>
              <div class="score-bar" aria-hidden="true">{bars}</div>
              <p class="score-rule">Five criteria, 0-2 each. 5 or higher is an AI Accept; below 5 is a Reject.</p>
            </section>

            <section class="panel-section decision-section">
              <h3>Your decision</h3>
              <p class="decision-help" data-help-for="{submission_id}">{escape(help_copy(record, submission))}</p>
              <div class="decision-buttons" role="group" aria-label="Review decision">
                <button class="decision-btn choice-reject" type="button" data-choice="reject" data-submission-id="{submission_id}" aria-pressed="{'true' if decision == 'reject' else 'false'}">
                  <svg class="button-icon" viewBox="0 0 20 20" aria-hidden="true" focusable="false"><path d="M5 5l10 10M15 5L5 15"/></svg>
                  Reject
                </button>
                <button class="decision-btn choice-accept" type="button" data-choice="accept" data-submission-id="{submission_id}" aria-pressed="{'true' if decision == 'accept' else 'false'}">
                  <svg class="button-icon" viewBox="0 0 20 20" aria-hidden="true" focusable="false"><path d="M4 10.5l4 4L16 6"/></svg>
                  Accept
                </button>
              </div>
              <div class="decision-state{state_class}" data-state-for="{submission_id}" aria-live="polite">{state_copy}</div>
              <p class="decision-rule">Scores are not editable here. A decision that differs from the AI recommendation is recorded as an override.</p>
            </section>

            <section class="panel-section">
              <h4>AI scoring</h4>
              <div class="criteria" aria-label="AI scoring by criterion">{criteria}
              </div>
            </section>

            <section class="panel-section">
              <h4>Fit summary</h4>
              <p class="fit-copy">{escape(submission["fit"])}</p>
              <div class="flag-list" aria-label="Review flags">{flags}</div>
            </section>
          </aside>
        </article>'''


def render_proposal(text: str) -> str:
    from cfp_data import render_sections

    return render_sections(text)


def render_review_page(
    wg: str,
    submissions: list[dict[str, Any]],
    batch_fingerprint: str,
    excluded: list[dict[str, str]] | None = None,
) -> str:
    meta = wg_meta(wg)
    cards = "\n".join(render_card(submission, {}) for submission in submissions)
    progress = review_progress(submissions, {})
    excluded_note = ""
    if excluded:
        items = "".join(
            f"<li>Row {escape(str(item.get('row', '')))}"
            f"{' (ID ' + escape(str(item['id'])) + ')' if item.get('id') else ''}: "
            f"{escape(str(item.get('reason', 'excluded')))}</li>"
            for item in excluded
        )
        excluded_note = (
            '<div class="excluded-note" role="note">'
            "<strong>Not included from this CSV export.</strong>"
            f"<ul>{items}</ul></div>"
        )
    initial_decisions = "{}"
    data = json.dumps(submissions, ensure_ascii=True).replace("</", "<\\/")
    page_title = f"{meta['code']}. {meta['name']} | CFP Review"
    return f'''<!doctype html>
<html lang="en-US">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="robots" content="noindex, nofollow, noarchive">
  <title>{escape(page_title)}</title>
  <link href="review.css" rel="stylesheet">
</head>
<body>
  <a class="skip-link" href="#main-content">Skip to main content</a>

  <header class="layout-header">
    <div class="layout-title">
      <div class="layout-container">
        <a class="title-header" href="https://www.ucsd.edu">UC San Diego</a>
        <span class="title-context">AI CFP Review</span>
      </div>
    </div>
  </header>

  <nav class="site-nav" aria-label="Primary navigation">
    <div class="layout-container">
      <span class="nav-current">Call for Presentations</span>
      <span class="nav-section">Submission review</span>
    </div>
  </nav>

  <main class="layout-main" id="main-content">
    <div class="layout-container">
      <ol class="breadcrumbs" aria-label="Breadcrumb">
        <li><a href="https://www.ucsd.edu">UC San Diego</a></li>
        <li>Call for Presentations</li>
        <li aria-current="page">{escape(meta["name"])}</li>
      </ol>

      <div class="shell">
        <section class="review-intro" aria-labelledby="page-heading">
          <div>
            <p class="eyebrow">{escape(meta["code"])}</p>
            <h1 id="page-heading">{escape(meta["name"])}</h1>
          </div>
          <div class="batch-summary" aria-label="Batch summary">
            <span><strong id="statSubmissions">{progress['total']}</strong> submissions</span>
            <span><strong id="statAiAccept">{progress['ai_accept']}</strong> AI accept</span>
            <span><strong id="statAwaiting">{progress['awaiting']}</strong> awaiting</span>
            <span><strong id="statAccepted">{progress['accepted']}</strong> accepted</span>
          </div>
        </section>

        <div class="review-progress" id="reviewProgress" role="status" aria-live="polite"></div>

        {excluded_note}

        <section class="cards" id="cards" aria-label="Submissions">{cards}
        </section>
      </div>
    </div>
  </main>

  <footer class="site-footer">
    <div class="layout-container">
      <p>UC San Diego, 9500 Gilman Dr., La Jolla, CA 92093</p>
      <p>&copy; 2026 Regents of the University of California</p>
    </div>
  </footer>

  <div class="toast" id="toast" role="status" aria-live="polite"></div>

  <script id="submission-data" type="application/json">{data}</script>
  <script id="decision-data" type="application/json">{initial_decisions}</script>
  <script>
    (function () {{
      'use strict';

      var SUBMISSIONS = JSON.parse(document.getElementById('submission-data').textContent);
      var decisions = JSON.parse(document.getElementById('decision-data').textContent);
      var batchFingerprint = {json.dumps(batch_fingerprint)};
      var noteTimers = {{}};
      var pending = {{}};
      var toast = document.getElementById('toast');
      var toastTimer;

      function showToast(message) {{
        toast.textContent = message;
        toast.classList.add('is-visible');
        clearTimeout(toastTimer);
        toastTimer = setTimeout(function () {{ toast.classList.remove('is-visible'); }}, 3600);
      }}

      function cardFor(id) {{
        return document.querySelector('[data-submission-id="' + id + '"].submission');
      }}

      function submissionById(id) {{
        return SUBMISSIONS.filter(function (submission) {{ return submission.id === id; }})[0];
      }}

      function recordFor(id) {{
        return decisions[id] || {{}};
      }}

      function stateCopy(record, submission) {{
        if (!record.decision) return 'Awaiting review';
        var agrees = record.decision === submission.ai;
        var label = record.decision === 'accept' ? 'Accept' : 'Reject';
        return (agrees ? 'Agrees with AI: ' : 'Overrides AI: ') + label;
      }}

      function helpCopy(record, submission) {{
        if (record.decision === 'accept') return 'Accepted for the working group package.';
        if (record.decision === 'reject') return 'Excluded from the working group package.';
        return 'AI recommends ' + (submission.ai === 'accept' ? 'Accept' : 'Reject') + ' at ' + submission.total + ' / 10.';
      }}

      function applyCard(submission) {{
        var record = recordFor(submission.id);
        var card = cardFor(submission.id);
        if (!card) return;
        card.setAttribute('data-decision', record.decision || '');
        card.querySelectorAll('[data-choice]').forEach(function (button) {{
          var active = button.getAttribute('data-choice') === record.decision;
          button.setAttribute('aria-pressed', active ? 'true' : 'false');
        }});
        var state = card.querySelector('[data-state-for="' + submission.id + '"]');
        if (state) {{
          state.textContent = stateCopy(record, submission);
          state.className = 'decision-state' + (record.decision ? ' is-' + record.decision : '');
        }}
        var help = card.querySelector('[data-help-for="' + submission.id + '"]');
        if (help) help.textContent = helpCopy(record, submission);
        var note = card.querySelector('[data-note-for="' + submission.id + '"]');
        if (note && document.activeElement !== note && note.value !== (record.note || '')) {{
          note.value = record.note || '';
        }}
      }}

      function updateStats() {{
        var reviewed = SUBMISSIONS.filter(function (submission) {{
          return recordFor(submission.id).decision === 'accept' || recordFor(submission.id).decision === 'reject';
        }});
        var accepted = SUBMISSIONS.filter(function (submission) {{ return recordFor(submission.id).decision === 'accept'; }});
        document.getElementById('statAwaiting').textContent = String(SUBMISSIONS.length - reviewed.length);
        document.getElementById('statAccepted').textContent = String(accepted.length);
        var progress = document.getElementById('reviewProgress');
        if (reviewed.length === SUBMISSIONS.length) {{
          progress.textContent = 'All ' + SUBMISSIONS.length + ' submissions reviewed. The package is ready to prepare.';
          progress.className = 'review-progress is-complete';
        }} else {{
          progress.textContent = reviewed.length + ' of ' + SUBMISSIONS.length + ' reviewed.';
          progress.className = 'review-progress';
        }}
      }}

      function setBusy(card, busy) {{
        if (!card) return;
        card.setAttribute('aria-busy', busy ? 'true' : 'false');
        card.querySelectorAll('.decision-btn').forEach(function (button) {{ button.disabled = busy; }});
      }}

      function postRecord(submission, update) {{
        var body = {{
          submission_id: submission.id,
          decision: update.decision,
          note: update.note,
          batch_fingerprint: batchFingerprint
        }};
        return fetch('api/decision', {{
          method: 'POST',
          headers: {{ 'Content-Type': 'application/json' }},
          body: JSON.stringify(body)
        }}).then(function (response) {{
          return response.json().catch(function () {{ return {{}}; }}).then(function (payload) {{
            if (!response.ok) throw new Error(payload.error || 'The review server did not save the change.');
            return payload;
          }});
        }});
      }}

      function setDecision(id, decision) {{
        var submission = submissionById(id);
        var card = cardFor(id);
        if (!submission || !card || pending[id]) return;
        var current = recordFor(id);
        if (current.decision === decision) return;
        var noteField = card.querySelector('[data-note-for="' + id + '"]');
        current.note = noteField ? noteField.value : (current.note || '');
        pending[id] = true;
        setBusy(card, true);
        var state = card.querySelector('[data-state-for="' + id + '"]');
        if (state) {{ state.textContent = 'Saving...'; state.className = 'decision-state'; }}
        postRecord(submission, {{ decision: decision, note: current.note || '' }})
          .then(function (payload) {{
            decisions[id] = payload.record;
            applyCard(submission);
            updateStats();
            showToast(decision === 'accept' ? 'Review saved: accepted.' : 'Review saved: rejected.');
          }})
          .catch(function (error) {{
            applyCard(submission);
            showToast('Not saved. ' + error.message);
          }})
          .then(function () {{
            pending[id] = false;
            setBusy(card, false);
          }});
      }}

      function saveNote(id, final) {{
        var submission = submissionById(id);
        var card = cardFor(id);
        var note = card && card.querySelector('[data-note-for="' + id + '"]');
        if (!submission || !note || pending[id]) return;
        var current = recordFor(id);
        if ((current.note || '') === note.value) return;
        pending[id] = true;
        if (final) setBusy(card, true);
        var noteState = card.querySelector('[data-note-state-for="' + id + '"]');
        if (noteState && final) noteState.textContent = 'Saving note...';
        postRecord(submission, {{ decision: current.decision || '', note: note.value }})
          .then(function (payload) {{
            decisions[id] = payload.record;
            if (noteState) noteState.textContent = 'Note saved.';
            updateStats();
          }})
          .catch(function (error) {{
            if (noteState) noteState.textContent = 'Note not saved. Try again.';
            showToast('Note not saved. ' + error.message);
          }})
          .then(function () {{
            pending[id] = false;
            if (final) setBusy(card, false);
          }});
      }}

      function loadDecisions() {{
        fetch('api/decisions', {{ cache: 'no-store' }})
          .then(function (response) {{
            if (!response.ok) throw new Error('The review server is not responding.');
            return response.json();
          }})
          .then(function (payload) {{
            decisions = payload.decisions || {{}};
            SUBMISSIONS.forEach(applyCard);
            updateStats();
          }})
          .catch(function (error) {{
            showToast('Could not refresh saved decisions. ' + error.message);
          }});
      }}

      document.addEventListener('click', function (event) {{
        var button = event.target.closest('[data-choice]');
        if (!button) return;
        setDecision(button.getAttribute('data-submission-id'), button.getAttribute('data-choice'));
      }});

      document.addEventListener('input', function (event) {{
        var note = event.target.closest('[data-note-for]');
        if (!note) return;
        var id = note.getAttribute('data-note-for');
        clearTimeout(noteTimers[id]);
        noteTimers[id] = setTimeout(function () {{ saveNote(id, false); }}, 800);
      }});

      document.addEventListener('focusout', function (event) {{
        var note = event.target.closest('[data-note-for]');
        if (!note) return;
        var id = note.getAttribute('data-note-for');
        clearTimeout(noteTimers[id]);
        saveNote(id, true);
      }});

      updateStats();
      loadDecisions();
    }}());
  </script>
</body>
</html>
'''


class DecisionStore:
    def __init__(self, wg_dir: Path):
        self.wg_dir = wg_dir
        self.decisions_path = wg_dir / "decisions.json"
        self.batch_path = wg_dir / "batch.json"
        self.lock_path = wg_dir / ".decisions.lock"
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)

    def _locked(self) -> Any:
        handle = self.lock_path.open("a+")
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        return handle

    def read(self) -> dict[str, Any]:
        data = load_json(self.decisions_path, {})
        return data if isinstance(data, dict) else {}

    def current_fingerprint(self) -> str:
        batch = load_json(self.batch_path, {})
        return str(batch.get("batch_fingerprint", "")) if isinstance(batch, dict) else ""

    def package_locked(self) -> bool:
        approval = load_json(self.wg_dir / "package" / "approval.json", {})
        return isinstance(approval, dict) and approval.get("stage") == "package"

    def update(self, payload: dict[str, Any]) -> dict[str, Any]:
        submission_id = str(payload.get("submission_id", "")).strip()
        decision = str(payload.get("decision", "")).strip()
        note = payload.get("note", "")
        fingerprint = str(payload.get("batch_fingerprint", "")).strip()

        if not submission_id or len(submission_id) > 100:
            raise ValueError("Invalid submission_id.")
        if decision not in {"", "accept", "reject"}:
            raise ValueError("decision must be accept, reject, or empty.")
        if not isinstance(note, str) or len(note) > 5000:
            raise ValueError("The note must be text of 5,000 characters or fewer.")
        if not fingerprint or fingerprint != self.current_fingerprint():
            raise RuntimeError("This review page belongs to an older batch. Refresh the page or request a new link.")
        if self.package_locked():
            raise PermissionError("The package approval is already recorded. Decisions are locked for this batch.")

        with self._locked():
            data = self.read()
            existing = data.get(submission_id)
            record = dict(existing) if isinstance(existing, dict) else {}
            previous_decision = record.get("decision")
            record["decision"] = decision
            record["note"] = note
            if decision and (decision != previous_decision or not record.get("reviewed_at")):
                record["reviewed_at"] = utc_now()
            else:
                record.setdefault("reviewed_at", "")
            record["updated_at"] = utc_now()
            record["batch_fingerprint"] = fingerprint
            data[submission_id] = record
            write_json_atomic(self.decisions_path, data)
            return record


class ReviewHandler(BaseHTTPRequestHandler):
    server_version = "CFPReview/1.0"

    def __init__(self, *args: Any, **kwargs: Any):
        self.app: ReviewApplication | ReviewHub = kwargs.pop("app")
        super().__init__(*args, **kwargs)

    def log_message(self, fmt: str, *args: Any) -> None:
        print(f"[review] {self.address_string()} {fmt % args}", flush=True)

    def common_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; style-src 'self' 'unsafe-inline'; script-src 'unsafe-inline'; "
            "img-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
        )

    def send_bytes(self, body: bytes, content_type: str, status: int = 200) -> None:
        self.send_response(status)
        self.common_headers()
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, payload: dict[str, Any], status: int = 200) -> None:
        self.send_bytes(json.dumps(payload, ensure_ascii=True).encode("utf-8"), "application/json; charset=utf-8", status)

    def route(self) -> tuple[str | None, str]:
        parts = [unquote(part) for part in urlsplit(self.path).path.split("/") if part]
        if len(parts) >= 2 and parts[0] == "r":
            return parts[1], "/".join(parts[2:])
        return None, urlsplit(self.path).path.lstrip("/")

    def app_for_token(self, token: str | None) -> ReviewApplication | None:
        if not token:
            return None
        if isinstance(self.app, ReviewHub):
            return self.app.app_for_token(token)
        if secrets.compare_digest(str(token), self.app.token):
            return self.app
        return None

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path in {"/health", "/healthz"}:
            if isinstance(self.app, ReviewHub):
                self.send_json({"ok": True, "working_groups": [app.wg for app in self.app.apps]})
            else:
                self.send_json({"ok": True, "working_group": self.app.wg})
            return
        token, route = self.route()
        app = self.app_for_token(token)
        if not app:
            self.send_json({"error": "Not found"}, 404)
            return
        if route in {"", "/"}:
            page = app.page()
            self.send_bytes(page.encode("utf-8"), "text/html; charset=utf-8")
            return
        if route == "review.css":
            self.send_bytes(app.css_path.read_bytes(), "text/css; charset=utf-8")
            return
        if route == "api/decisions":
            fingerprint = app.store.current_fingerprint()
            if fingerprint != app.batch_fingerprint:
                self.send_json({"error": "This review page belongs to an older batch."}, 409)
                return
            self.send_json({"decisions": app.store.read(), "batch_fingerprint": fingerprint})
            return
        self.send_json({"error": "Not found"}, 404)

    def do_POST(self) -> None:
        token, route = self.route()
        app = self.app_for_token(token)
        if not app or route != "api/decision":
            self.send_json({"error": "Not found"}, 404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.send_json({"error": "Invalid content length."}, 400)
            return
        if length <= 0 or length > MAX_BODY:
            self.send_json({"error": "Invalid request size."}, 400)
            return
        try:
            payload = json.loads(self.rfile.read(length))
        except (json.JSONDecodeError, UnicodeDecodeError):
            self.send_json({"error": "Invalid JSON."}, 400)
            return
        if not isinstance(payload, dict):
            self.send_json({"error": "Expected a JSON object."}, 400)
            return
        if str(payload.get("submission_id", "")) not in app.submission_ids:
            self.send_json({"error": "Unknown submission for this working group."}, 400)
            return
        try:
            record = app.store.update(payload)
        except PermissionError as exc:
            self.send_json({"error": str(exc)}, 409)
            return
        except RuntimeError as exc:
            self.send_json({"error": str(exc)}, 409)
            return
        except ValueError as exc:
            self.send_json({"error": str(exc)}, 400)
            return
        self.send_json({"ok": True, "submission_id": payload["submission_id"], "record": record})


class ReviewApplication:
    def __init__(
        self,
        wg: str,
        wg_dir: Path,
        token: str,
        batch_fingerprint: str,
        submissions: list[dict[str, Any]],
        css_path: Path,
    ):
        self.wg = wg
        self.wg_dir = wg_dir
        self.token = token
        self.batch_fingerprint = batch_fingerprint
        self.submissions = submissions
        self.submission_ids = {str(item["id"]) for item in submissions}
        self.css_path = css_path
        self.store = DecisionStore(wg_dir)
        self._page: str | None = None

    def page(self) -> str:
        if self._page is None:
            self._page = render_review_page(
                self.wg,
                self.submissions,
                self.batch_fingerprint,
            )
        return self._page


class ReviewHub:
    def __init__(self, apps: list[ReviewApplication]):
        if not apps:
            raise ValueError("At least one review application is required.")
        self.apps = apps
        self.css_path = apps[0].css_path

    def app_for_token(self, token: str) -> ReviewApplication | None:
        for app in self.apps:
            if secrets.compare_digest(str(token), app.token):
                return app
        return None


class ReviewHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], app: ReviewApplication | ReviewHub):
        self.app = app
        super().__init__(address, ReviewHandler)
        self.handler_class = ReviewHandler

    def finish_request(self, request: Any, client_address: Any) -> None:
        self.RequestHandlerClass(request, client_address, self, app=self.app)


def serve(app: ReviewApplication | ReviewHub, host: str, port: int) -> None:
    server = ReviewHTTPServer((host, port), app)
    if isinstance(app, ReviewHub):
        for review_app in app.apps:
            print(f"Serving {review_app.wg} review on http://{host}:{port}/r/{review_app.token}/", flush=True)
    else:
        print(f"Serving {app.wg} review on http://{host}:{port}/r/{app.token}/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
