#!/usr/bin/env python3
"""Render and serve the local CFP review page with locked decision storage."""

from __future__ import annotations

import fcntl
import html
import json
import secrets
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import unquote, urlsplit

from cfp_data import (
    load_json,
    object_hash,
    review_progress,
    review_record_complete,
    utc_now,
    validation_label,
    wg_meta,
    write_json_atomic,
)
from cfp_sync import clear_resolved_conflict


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


def package_copy(state: dict[str, Any], output_label: str) -> str:
    phase = str(state.get("phase", "awaiting"))
    reviewed = int(state.get("reviewed", 0) or 0)
    total = int(state.get("total", 0) or 0)
    accepted = int(state.get("accepted", 0) or 0)
    expected = int(state.get("documents_expected", 0) or 0)
    recorded = int(state.get("documents_recorded", 0) or 0)
    if phase == "awaiting":
        return f"{reviewed} of {total} reviewed. Generate becomes available when every submission is decided."
    if phase == "ready" and accepted == 0:
        return f"{reviewed} of {total} reviewed. No submissions were accepted, so no documents will be created."
    if phase == "ready":
        return f"{reviewed} of {total} reviewed. {accepted} accepted for {output_label}."
    if phase == "requested":
        return f"{accepted} accepted. Review the exact package before creating documents in {output_label}."
    if phase == "approved":
        return f"Approved for {output_label}. The package watcher is creating {expected} document{'s' if expected != 1 else ''}."
    if phase == "complete":
        return f"Complete. {recorded} document{'s' if recorded != 1 else ''} in {output_label}."
    if phase == "no_action":
        return "Every submission was rejected. No documents or package message will be created."
    return "The package state could not be read. Try again in a moment."


def render_package_bar(state: dict[str, Any], output_label: str) -> str:
    phase = str(state.get("phase", "awaiting"))
    accepted = int(state.get("accepted", 0) or 0)
    label = "Generate submission documents"
    disabled = " disabled"
    if phase == "ready":
        disabled = ""
        if accepted == 0:
            label = "Complete with no documents"
    elif phase in {"requested", "approved", "complete", "no_action"}:
        disabled = " disabled"
    return f'''
        <section class="package-bar" id="packageBar" data-package-state="{escape(phase)}" aria-labelledby="packageHeading">
          <div class="package-main">
            <p class="eyebrow">Working group output</p>
            <h2 id="packageHeading">Submission documents</h2>
            <p class="package-copy" id="packageCopy">{escape(package_copy(state, output_label))}</p>
          </div>
          <div class="package-actions">
            <button class="package-btn" id="generateButton" type="button"{disabled}>
              <svg class="button-icon" viewBox="0 0 20 20" aria-hidden="true" focusable="false"><path d="M4 2.5h7l5 5v10H4z"/><path d="M11 2.5v5h5"/></svg>
              <span id="generateLabel">{escape(label)}</span>
            </button>
          </div>
          <div class="package-panel" id="packagePanel" hidden></div>
        </section>'''


def render_review_page(
    wg: str,
    submissions: list[dict[str, Any]],
    batch_fingerprint: str,
    excluded: list[dict[str, str]] | None = None,
    package_state: dict[str, Any] | None = None,
    output_label: str = "",
) -> str:
    meta = wg_meta(wg)
    output_label = output_label or f"Output/{meta['code']}. {meta['name']}"
    package_state = package_state or {
        "phase": "awaiting",
        "total": len(submissions),
        "reviewed": 0,
        "accepted": 0,
        "documents_expected": 0,
        "documents_recorded": 0,
        "accepted_submissions": [],
        "locked": False,
        "no_action": False,
    }
    cards = "\n".join(render_card(submission, {}) for submission in submissions)
    package_bar = render_package_bar(package_state, output_label)
    package_json = json.dumps(package_state, ensure_ascii=True).replace("</", "<\\/")
    progress = review_progress(submissions, {})
    excluded_note = ""
    if excluded:
        items = "".join(
            f"<li>{'Row ' + escape(str(item['row'])) if item.get('row') else 'Submission'}"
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

        {package_bar}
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
  <script id="package-data" type="application/json">{package_json}</script>
  <script>
    (function () {{
      'use strict';

      var SUBMISSIONS = JSON.parse(document.getElementById('submission-data').textContent);
      var decisions = JSON.parse(document.getElementById('decision-data').textContent);
      var packageState = JSON.parse(document.getElementById('package-data').textContent);
      var batchFingerprint = {json.dumps(batch_fingerprint)};
      var noteTimers = {{}};
      var pending = {{}};
      var packageBusy = false;
      var packagePoll = null;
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

      function reviewedCount() {{
        return SUBMISSIONS.filter(function (submission) {{
          var decision = recordFor(submission.id).decision;
          return decision === 'accept' || decision === 'reject';
        }}).length;
      }}

      function acceptedCount() {{
        return SUBMISSIONS.filter(function (submission) {{ return recordFor(submission.id).decision === 'accept'; }}).length;
      }}

      function clientPhase() {{
        if (['requested', 'approved', 'complete', 'no_action'].indexOf(packageState.phase) !== -1) return packageState.phase;
        if (reviewedCount() < SUBMISSIONS.length) return 'awaiting';
        if (acceptedCount() === 0) return 'ready_empty';
        return 'ready';
      }}

      function phaseCopy(phase) {{
        var reviewed = reviewedCount();
        var accepted = acceptedCount();
        var total = SUBMISSIONS.length;
        var label = packageState.output_label || 'the working group output folder';
        var expected = packageState.documents_expected || accepted;
        var recorded = packageState.documents_recorded || 0;
        if (phase === 'awaiting') return reviewed + ' of ' + total + ' reviewed. Generate becomes available when every submission is decided.';
        if (phase === 'ready_empty') return reviewed + ' of ' + total + ' reviewed. No submissions were accepted, so no documents will be created.';
        if (phase === 'ready') return reviewed + ' of ' + total + ' reviewed. ' + accepted + ' accepted for ' + label + '.';
        if (phase === 'requested') return accepted + ' accepted. Confirm the exact package before creating documents in ' + label + '.';
        if (phase === 'approved') return 'Approved for ' + label + '. The package watcher is creating ' + expected + ' document' + (expected === 1 ? '' : 's') + '.';
        if (phase === 'complete') return 'Complete. ' + recorded + ' document' + (recorded === 1 ? '' : 's') + ' in ' + label + '.';
        if (phase === 'no_action') return 'Every submission was rejected. No documents or package message will be created.';
        return 'The package state could not be read. Try again in a moment.';
      }}

      function escapeHtml(value) {{
        return String(value).replace(/[&<>"']/g, function (char) {{
          return {{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[char];
        }});
      }}

      function renderPackagePanel(phase) {{
        var panel = document.getElementById('packagePanel');
        if (!panel) return;
        var expected = packageState.documents_expected || acceptedCount();
        var recorded = packageState.documents_recorded || 0;
        var label = packageState.output_label || 'the working group output folder';
        var hash = packageState.manifest_hash || '';
        if (phase === 'requested') {{
          panel.hidden = false;
          panel.innerHTML = '<div class="package-card">' +
            '<p class="eyebrow">Ready to create</p>' +
            '<p><strong>' + expected + ' document' + (expected === 1 ? '' : 's') + '</strong> will be created in <strong>' + escapeHtml(label) + '</strong>.</p>' +
            '<p class="package-hash">Manifest <code>' + escapeHtml(hash) + '</code></p>' +
            '<div class="package-buttons">' +
            '<button class="package-btn is-primary" id="approvePackageButton" type="button">Create ' + expected + ' document' + (expected === 1 ? '' : 's') + '</button>' +
            '<button class="package-btn is-secondary" id="cancelPackageButton" type="button">Cancel</button>' +
            '</div>' +
            '<p class="package-hint">Decisions are locked once generation starts.</p>' +
            '</div>';
          return;
        }}
        if (phase === 'approved') {{
          panel.hidden = false;
          var watchStatus = packageState.watch && packageState.watch.status ? packageState.watch.status : 'queued';
          var error = packageState.watch && packageState.watch.last_error ? '<p class="package-error">' + escapeHtml(packageState.watch.last_error) + '</p>' : '';
          panel.innerHTML = '<div class="package-card is-approved">' +
            '<p class="eyebrow">Approved</p>' +
            '<p>The package watcher is creating documents in <strong>' + escapeHtml(label) + '</strong>. ' + recorded + ' of ' + expected + ' recorded.</p>' +
            '<div class="package-progress" role="progressbar" aria-valuemin="0" aria-valuemax="' + expected + '" aria-valuenow="' + recorded + '"><span style="width:' + (expected ? Math.round((recorded / expected) * 100) : 0) + '%"></span></div>' +
            '<p class="package-hint">Watcher status: ' + escapeHtml(watchStatus) + '</p>' + error +
            '</div>';
          return;
        }}
        if (phase === 'complete') {{
          panel.hidden = false;
          var link = packageState.folder_url ? '<p><a href="' + escapeHtml(packageState.folder_url) + '" target="_blank" rel="noopener">Open ' + escapeHtml(label) + '</a></p>' : '';
          panel.innerHTML = '<div class="package-card is-complete"><p class="eyebrow">Complete</p><p><strong>' + recorded + ' document' + (recorded === 1 ? '' : 's') + '</strong> created in <strong>' + escapeHtml(label) + '</strong>.</p>' + link + '</div>';
          return;
        }}
        if (phase === 'no_action') {{
          panel.hidden = false;
          panel.innerHTML = '<div class="package-card is-complete"><p class="eyebrow">Complete</p><p>No accepted submissions. Nothing was created.</p></div>';
          return;
        }}
        panel.hidden = true;
        panel.innerHTML = '';
      }}

      function updatePackageBar() {{
        var bar = document.getElementById('packageBar');
        var button = document.getElementById('generateButton');
        var label = document.getElementById('generateLabel');
        var copy = document.getElementById('packageCopy');
        if (!bar || !button || !label || !copy) return;
        var phase = clientPhase();
        var locked = !!packageState.locked || ['requested', 'approved', 'complete', 'no_action'].indexOf(phase) !== -1;
        bar.setAttribute('data-package-state', phase);
        copy.textContent = phaseCopy(phase);
        button.hidden = ['approved', 'complete', 'no_action', 'requested'].indexOf(phase) !== -1;
        button.disabled = packageBusy || phase === 'awaiting' || locked;
        label.textContent = phase === 'ready_empty' ? 'Complete with no documents' : 'Generate submission documents';
        renderPackagePanel(phase);
        document.querySelectorAll('.decision-btn').forEach(function (decisionButton) {{
          decisionButton.disabled = locked || packageBusy;
        }});
        document.querySelectorAll('[data-note-for]').forEach(function (note) {{
          note.disabled = locked;
        }});
      }}

      function postJson(url, body) {{
        return fetch(url, {{
          method: 'POST',
          headers: {{ 'Content-Type': 'application/json' }},
          body: JSON.stringify(body)
        }}).then(function (response) {{
          return response.json().catch(function () {{ return {{}}; }}).then(function (payload) {{
            if (!response.ok) throw new Error(payload.error || 'The review server did not complete the request.');
            return payload;
          }});
        }});
      }}

      function startPackagePoll() {{
        if (packagePoll) return;
        packagePoll = setInterval(refreshPackageState, 5000);
      }}

      function stopPackagePoll() {{
        if (!packagePoll) return;
        clearInterval(packagePoll);
        packagePoll = null;
      }}

      function refreshPackageState() {{
        return fetch('api/package-state', {{ cache: 'no-store' }})
          .then(function (response) {{
            if (!response.ok) throw new Error('The review server is not responding.');
            return response.json();
          }})
          .then(function (payload) {{
            packageState = payload.package || packageState;
            updatePackageBar();
            if (packageState.phase === 'approved') startPackagePoll();
            if (packageState.phase === 'complete' || packageState.phase === 'no_action') stopPackagePoll();
          }})
          .catch(function (error) {{
            showToast('Could not refresh document status. ' + error.message);
          }});
      }}

      function generatePackage() {{
        if (packageBusy) return;
        if (reviewedCount() < SUBMISSIONS.length) return;
        packageBusy = true;
        updatePackageBar();
        postJson('api/generate', {{ batch_fingerprint: batchFingerprint }})
          .then(function (payload) {{
            packageState = payload.package || packageState;
            showToast(packageState.no_action ? 'Review completed with no documents.' : 'Package prepared. Confirm to create documents.');
            updatePackageBar();
          }})
          .catch(function (error) {{
            showToast('Could not prepare documents. ' + error.message);
          }})
          .then(function () {{
            packageBusy = false;
            updatePackageBar();
          }});
      }}

      function approvePackage() {{
        if (packageBusy || !packageState.manifest_hash) return;
        packageBusy = true;
        updatePackageBar();
        postJson('api/package-approve', {{
          batch_fingerprint: batchFingerprint,
          manifest_hash: packageState.manifest_hash
        }})
          .then(function (payload) {{
            packageState = payload.package || packageState;
            showToast('Documents approved. The package watcher is starting.');
            updatePackageBar();
            startPackagePoll();
          }})
          .catch(function (error) {{
            showToast('Approval was not recorded. ' + error.message);
          }})
          .then(function () {{
            packageBusy = false;
            updatePackageBar();
          }});
      }}

      function cancelPackage() {{
        if (packageBusy) return;
        packageBusy = true;
        updatePackageBar();
        postJson('api/generate-cancel', {{ batch_fingerprint: batchFingerprint }})
          .then(function (payload) {{
            packageState = payload.package || packageState;
            showToast('Generation cancelled. Decisions are editable again.');
            updatePackageBar();
          }})
          .catch(function (error) {{
            showToast('Could not cancel generation. ' + error.message);
          }})
          .then(function () {{
            packageBusy = false;
            updatePackageBar();
          }});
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
          progress.textContent = 'All ' + SUBMISSIONS.length + ' submissions reviewed. Generate the submission documents below.';
          progress.className = 'review-progress is-complete';
        }} else {{
          progress.textContent = reviewed.length + ' of ' + SUBMISSIONS.length + ' reviewed.';
          progress.className = 'review-progress';
        }}
        updatePackageBar();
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
        if (packageState.locked || ['requested', 'approved', 'complete', 'no_action'].indexOf(packageState.phase) !== -1) {{
          showToast('Decisions are locked for this package.');
          return;
        }}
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
        if (packageState.locked || ['requested', 'approved', 'complete', 'no_action'].indexOf(packageState.phase) !== -1) return;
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
        if (event.target.closest('#generateButton')) {{ generatePackage(); return; }}
        if (event.target.closest('#approvePackageButton')) {{ approvePackage(); return; }}
        if (event.target.closest('#cancelPackageButton')) {{ cancelPackage(); return; }}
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
      refreshPackageState();
      setInterval(function () {{
        if (Object.keys(pending).some(function (key) {{ return pending[key]; }})) return;
        var active = document.activeElement;
        if (active && active.matches && active.matches('[data-note-for]')) return;
        loadDecisions();
      }}, 10000);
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
        if isinstance(approval, dict) and approval.get("stage") == "package":
            return True
        request = load_json(self.wg_dir / "package" / "generate_request.json", {})
        return isinstance(request, dict) and bool(request.get("manifest_hash"))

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
            raise PermissionError("Document generation is already requested or approved. Decisions are locked for this batch.")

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
            clear_resolved_conflict(self.wg_dir, submission_id, decision)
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
        if route == "api/package-state":
            fingerprint = app.store.current_fingerprint()
            if fingerprint != app.batch_fingerprint:
                self.send_json({"error": "This review page belongs to an older batch."}, 409)
                return
            self.send_json({"package": app.package_state()})
            return
        self.send_json({"error": "Not found"}, 404)

    def read_payload(self) -> dict[str, Any] | None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.send_json({"error": "Invalid content length."}, 400)
            return None
        if length <= 0 or length > MAX_BODY:
            self.send_json({"error": "Invalid request size."}, 400)
            return None
        try:
            payload = json.loads(self.rfile.read(length))
        except (json.JSONDecodeError, UnicodeDecodeError):
            self.send_json({"error": "Invalid JSON."}, 400)
            return None
        if not isinstance(payload, dict):
            self.send_json({"error": "Expected a JSON object."}, 400)
            return None
        return payload

    def do_POST(self) -> None:
        token, route = self.route()
        app = self.app_for_token(token)
        if not app or route not in {"api/decision", "api/generate", "api/package-approve", "api/generate-cancel"}:
            self.send_json({"error": "Not found"}, 404)
            return
        payload = self.read_payload()
        if payload is None:
            return
        if route == "api/decision":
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
            return
        if payload.get("batch_fingerprint") != app.batch_fingerprint:
            self.send_json({"error": "This review page belongs to an older batch."}, 409)
            return
        try:
            if route == "api/generate":
                package = app.generate()
            elif route == "api/package-approve":
                package = app.approve(
                    str(payload.get("manifest_hash", "")),
                    "Reviewer (review page)",
                    "Approved in the review page.",
                )
            else:
                package = app.cancel()
        except PermissionError as exc:
            self.send_json({"error": str(exc)}, 409)
            return
        except RuntimeError as exc:
            self.send_json({"error": str(exc)}, 409)
            return
        except ValueError as exc:
            self.send_json({"error": str(exc)}, 400)
            return
        self.send_json({"ok": True, "package": package})


class ReviewApplication:
    def __init__(
        self,
        wg: str,
        wg_dir: Path,
        token: str,
        batch_fingerprint: str,
        submissions: list[dict[str, Any]],
        css_path: Path,
        output_label: str = "",
        folder_url: str = "",
        stage_package: Callable[[], dict[str, Any]] | None = None,
        approve_package: Callable[[str, str, str], dict[str, Any]] | None = None,
        clear_package: Callable[[], dict[str, Any]] | None = None,
        watcher_notify: Callable[[str, str], None] | None = None,
        generate_notice: Callable[[dict[str, Any]], None] | None = None,
        excluded: list[dict[str, str]] | None = None,
    ):
        self.wg = wg
        self.wg_dir = wg_dir
        self.token = token
        self.batch_fingerprint = batch_fingerprint
        self.submissions = submissions
        self.submission_ids = {str(item["id"]) for item in submissions}
        self.css_path = css_path
        self.output_label = output_label
        self.folder_url = folder_url
        self.stage_package = stage_package
        self.approve_package = approve_package
        self.clear_package = clear_package
        self.watcher_notify = watcher_notify
        self.generate_notice = generate_notice
        self.excluded = excluded or []
        self.store = DecisionStore(wg_dir)

    @property
    def package_dir(self) -> Path:
        return self.wg_dir / "package"

    @contextmanager
    def package_lock(self) -> Any:
        path = self.package_dir / ".generate.lock"
        path.parent.mkdir(parents=True, exist_ok=True)
        handle = path.open("a+")
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            yield
        finally:
            handle.close()

    def package_state(self) -> dict[str, Any]:
        decisions = self.store.read()
        progress = review_progress(self.submissions, decisions)
        request = load_json(self.package_dir / "generate_request.json", {})
        manifest = load_json(self.package_dir / "manifest.json", {})
        approval = load_json(self.package_dir / "approval.json", {})
        receipts = load_json(self.package_dir / "receipts.json", {})
        receipt = load_json(self.package_dir / "receipt.json", {})
        watch = load_json(self.package_dir / "watch.json", {})
        request = request if isinstance(request, dict) else {}
        manifest = manifest if isinstance(manifest, dict) else {}
        approval = approval if isinstance(approval, dict) else {}
        receipts = receipts if isinstance(receipts, dict) else {}
        receipt = receipt if isinstance(receipt, dict) else {}
        watch = watch if isinstance(watch, dict) else {}
        documents = receipts.get("documents", {}) if isinstance(receipts.get("documents"), dict) else {}
        documents_expected = len(manifest.get("documents", [])) if isinstance(manifest.get("documents"), list) else 0
        documents_recorded = len(documents)
        no_action = bool(manifest.get("no_action") or request.get("no_action"))
        approved = bool(
            manifest.get("manifest_hash")
            and approval.get("manifest_hash") == manifest.get("manifest_hash")
            and approval.get("stage") == "package"
        )
        complete = bool(
            no_action
            or (
                approved
                and receipts.get("manifest_hash") == manifest.get("manifest_hash")
                and receipt.get("manifest_hash") == manifest.get("manifest_hash")
                and documents_recorded == documents_expected
            )
        )
        if complete:
            phase = "no_action" if no_action else "complete"
        elif approved:
            phase = "approved"
        elif request.get("manifest_hash"):
            phase = "requested"
        elif progress["awaiting"]:
            phase = "awaiting"
        elif progress["total"]:
            phase = "ready"
        else:
            phase = "awaiting"
        accepted_ids = [
            str(item["id"]) for item in self.submissions if decisions.get(str(item["id"]), {}).get("decision") == "accept"
        ]
        return {
            "phase": phase,
            "total": progress["total"],
            "reviewed": progress["reviewed"],
            "accepted": progress["accepted"],
            "accepted_submissions": accepted_ids,
            "documents_expected": documents_expected,
            "documents_recorded": documents_recorded,
            "manifest_hash": request.get("manifest_hash") or manifest.get("manifest_hash", ""),
            "requested_at": request.get("requested_at", ""),
            "approved_at": approval.get("approved_at", ""),
            "output_label": self.output_label,
            "folder_url": self.folder_url,
            "locked": bool(request.get("manifest_hash") or approved),
            "no_action": no_action,
            "watch": watch,
        }

    def generate(self) -> dict[str, Any]:
        if self.stage_package is None:
            raise RuntimeError("Package generation is not available on this review server.")
        with self.package_lock():
            request = load_json(self.package_dir / "generate_request.json", {})
            request = request if isinstance(request, dict) else {}
            if request.get("manifest_hash"):
                if request.get("batch_fingerprint") == self.batch_fingerprint:
                    return self.package_state()
                raise RuntimeError("A generation request belongs to a different batch. Reconcile it before continuing.")
            decisions = self.store.read()
            progress = review_progress(self.submissions, decisions)
            if progress["awaiting"]:
                raise ValueError(
                    "Every submission must be reviewed before generating documents. Awaiting: "
                    + str(progress["awaiting"])
                )
            manifest = self.stage_package()
            decision_payload = {
                str(item["id"]): decisions.get(str(item["id"]), {}) for item in self.submissions
            }
            payload = {
                "schema_version": 1,
                "batch_fingerprint": self.batch_fingerprint,
                "decisions_hash": object_hash(decision_payload),
                "requested_at": utc_now(),
                "manifest_hash": manifest.get("manifest_hash", ""),
                "accepted_count": manifest.get("accepted_submission_count", 0),
                "documents": [
                    {
                        "submission_id": document.get("submission_id"),
                        "doc_title": document.get("doc_title"),
                        "folder_id": document.get("folder_id"),
                    }
                    for document in manifest.get("documents", [])
                ],
                "no_action": bool(manifest.get("no_action")),
                "source": "review_page",
            }
            write_json_atomic(self.package_dir / "generate_request.json", payload)
            if self.generate_notice is not None:
                try:
                    self.generate_notice(payload)
                except Exception as exc:  # the request is saved; the watcher still sees it
                    print(f"[review] operator notice failed for {self.wg}: {exc}", flush=True)
            return self.package_state()

    def approve(self, manifest_hash: str, approved_by: str, note: str) -> dict[str, Any]:
        if self.approve_package is None:
            raise RuntimeError("Package approval is not available on this review server.")
        with self.package_lock():
            request = load_json(self.package_dir / "generate_request.json", {})
            request = request if isinstance(request, dict) else {}
            if not request.get("manifest_hash"):
                raise ValueError("Generate the submission documents before approving the package.")
            if request.get("no_action"):
                raise ValueError("There are no accepted submissions to approve.")
            if manifest_hash != request.get("manifest_hash"):
                raise ValueError("The approval does not match the prepared package. Refresh the page and try again.")
            decisions = self.store.read()
            decision_payload = {
                str(item["id"]): decisions.get(str(item["id"]), {}) for item in self.submissions
            }
            if object_hash(decision_payload) != request.get("decisions_hash"):
                raise ValueError("A review decision changed after the package was prepared. Cancel and prepare it again.")
            self.approve_package(manifest_hash, approved_by, note)
            if self.watcher_notify is not None:
                try:
                    self.watcher_notify(self.wg, manifest_hash)
                except Exception as exc:  # notification is best effort; the watcher schedule still picks it up
                    print(f"[review] watcher notification failed for {self.wg}: {exc}", flush=True)
            return self.package_state()

    def cancel(self) -> dict[str, Any]:
        if self.clear_package is None:
            raise RuntimeError("Package cancellation is not available on this review server.")
        with self.package_lock():
            approval = load_json(self.package_dir / "approval.json", {})
            if isinstance(approval, dict) and approval.get("manifest_hash"):
                raise PermissionError("The package is already approved and cannot be cancelled from the review page.")
            receipts = load_json(self.package_dir / "receipts.json", {})
            if isinstance(receipts, dict) and receipts.get("documents"):
                raise PermissionError("Google Doc receipts already exist. Reconcile the output folder first.")
            self.clear_package()
            return self.package_state()

    def page(self) -> str:
        return render_review_page(
            self.wg,
            self.submissions,
            self.batch_fingerprint,
            excluded=self.excluded,
            package_state=self.package_state(),
            output_label=self.output_label,
        )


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
