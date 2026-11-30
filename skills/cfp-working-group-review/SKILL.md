---
name: cfp-working-group-review
description: Run the UC AI CFP weekly working-group review through Harness actions, including Input intake, scoring, review, and approved Output Docs. Use when asked to start, continue, check, or repair the weekly CFP workflow.
---

# CFP Working Group Review

This is a Harness-native workflow. The operator uses the skill chip and chat actions only. Do not show Python or terminal instructions, ask the operator to run scripts, or ask them to edit local files. The bundled deterministic runtime is an implementation detail you invoke through Harness.

For the end-user walkthrough, read [README.md](README.md). Use [references/scoring.md](references/scoring.md) for the rubric, [references/release-contract.md](references/release-contract.md) before external writes, and [references/harness-setup.md](references/harness-setup.md) only when the environment check reports a blocker.

## Harness actions

The skill exposes five friendly Harness controls. The default skill invocation is **Start / continue review**. There are no separate environment, import, scoring, serving, package, or export actions for the operator to invoke.

| Control | Friendly command | Also understood as | Result |
|---|---|---|---|
| Start review | `$cfp-working-group-review Review this week` | start, begin, kick off, run | Finds new Input CSVs, scores submissions, prepares review pages, and advances to the first human gate. |
| Continue review | `$cfp-working-group-review Continue` | resume, keep going, next, pick up where we left off | Resumes the same review and stages or delivers packages once every submission is decided. |
| Status | `$cfp-working-group-review Status` | progress, where are we, what's left | Reports phase, review progress, accepted count, package state, and blockers for every WG. |
| Fix | `$cfp-working-group-review Fix` | repair, retry safely, something failed, it broke | Diagnoses an interrupted release or missing receipt without creating duplicates. |
| Start over | `$cfp-working-group-review Start over` | new batch, fresh review, replace this week | Archives the current local working copy and deliberately begins again from the current Input CSV. Use only after reconciling any Docs already created. |

`$cfp-working-group-review Help` opens a short menu of these controls and points to the next useful action. Short commands are case-insensitive and do not require punctuation.

Use **Start review** or **Continue** according to where the week stands. Both enter the same resumable workflow, and the skill determines the safe phase automatically.

Do not ask the operator to choose a working group unless they ask to limit the run. The normal action covers all five WGs.

## Start / continue behavior

Use the bundled runtime to determine and execute the next safe phase. The action is idempotent and may be repeated as review and approvals advance.

1. Check the Harness environment first. Stop before any external write if Google Drive or Teams access is missing.
2. Scan the five named Input folders for new CSV hashes and read new files through the Drive connector (see **Source access**). Store one new CSV per WG in private local state.
3. If no new CSV exists, leave that WG alone and continue based on its existing phase.
4. For a WG that needs scoring, create the five-criterion scoring template and score every complete submission according to [references/scoring.md](references/scoring.md). Write the completed scores privately.
5. Validate every score. Then render one review page per WG and advance each WG to `awaiting_review`.
6. Serve all prepared review pages from one local review server with a distinct token per WG.
7. Present the WG names, submission counts, exact Teams messages, and manifest hashes. Request the review-message approval, send only after it is recorded, and record the returned message IDs.
8. During review, make no Docs and stage no package. Wait for Mila's binary decisions.
9. When every submission in a WG is reviewed, stage the package automatically. If no submission was accepted, mark the WG `no_action` and stop: no Doc, no package Teams message, and no package approval.
10. For a non-empty package, request one approval bound to the exact manifest hash. Create only accepted Docs, record every Doc receipt, then send and record the one package message.

The review gate is asynchronous. The skill cannot create Docs until Mila has reviewed the submissions; after she finishes, **Continue** resumes the workflow.

## UI-only operating rules

- The skill chip is the control surface. Never tell the user to open a terminal, run Python, paste an instruction to execute locally, or manage state files.
- Use Google and Teams connector tools for external reads and writes. Use the bundled runtime for deterministic parsing, scoring validation, rendering, approvals, and receipts.
- Do not expose local paths, script names, hashes as homework, or raw JSON unless the operator asks for audit detail.
- Show concise UI-friendly summaries: WG, phase, submission count, awaiting count, accepted count, destination, and the next action.
- Keep the five WGs separate. Each has its own CSV, scores, review token, decisions, package, and Teams message.
- Use the built-in workspace map. It contains all ten Drive folder IDs and Mila's verified 1:1 chat. Never ask for folder IDs or chat IDs.
- Score every submission before review. Use five criteria, 0-2 each, for 10 points. `total >= 5` is AI Accept; below `5` is AI Reject. The reviewer never edits scores.
- Always keep the automatic `Manual review:` flags for a missing or non-UC Work Email, a provided non-UC Contact Email, a Student/Alumni role, or any criterion scored `0`. These flags do not change the AI total or the AI recommendation. They must remain visible in the review page and the package Doc.
- A submission enters a package only when Mila selects Accept. Reject means no Doc, regardless of the AI score.
- Make exactly one business approval request per external stage, bound to the exact manifest hash and action envelope.
- The release authorization check is not an external write. Execute only its returned actions.
- Never create a decision CSV or ask the reviewer to manipulate files. The reviewer only selects Reject or Accept and may add a note.
- Keep review tokens, decisions, proposals, and submitter details private. Private local state never belongs in the shared Drive folder.

## Source access

Read submissions only through the Google Drive connector. This applies to every CSV in the five Input folders and to every verification read of an Output folder.

- List a WG Input folder with `googleworkspace_drive_search` scoped to that folder's ID, then fetch a chosen file's bytes with `googleworkspace_drive_content_get`. Confirm identity with `googleworkspace_drive_item_get` when the search result is ambiguous.
- Never use browser automation to reach Drive. Do not open Drive in the Harness preview or any other browser, do not scrape a Drive page, and do not ask the operator to download a CSV and upload it again. The connector is the only supported source path.
- Never retype, summarize, or reconstruct CSV payloads by hand. The bytes must come from the connector into the bundled runtime, unchanged.
- `googleworkspace_drive_content_get` returns file content base64-encoded. Decode it with the bundled runtime, write the decoded bytes to the WG inbox in private local state, then verify before intake: the decoded length matches the item's reported `size`, and the bytes decode as UTF-8 with a cp1252 fallback for older Excel exports. Stop and report a mismatch instead of importing a truncated or garbled file.
- Compare the SHA-256 of the decoded file against the batch fingerprint, so an unchanged CSV is never re-scored and a changed CSV in an open review blocks the run as described in **Recovery**.
- If Drive content read is unavailable or denied, report a **Blocked** environment and stop before any external write. Do not substitute a browser read or a manual file exchange.
- Folder IDs and names come from the built-in workspace map. Never ask the operator for an ID, a share link, or a file path.

## Review page

The reviewer clicks the Teams link and sees one WG per page. The page shows the AI triage, five criterion scores and rationales, fit summary, flags, and full proposal. Buttons start neutral and change to red or green only after the server confirms a saved decision.

Every decision is one of:

| AI recommendation | Reviewer decision | Recorded result |
|---|---|---|
| Accept | Accept | Agrees with AI: Accept |
| Reject | Reject | Agrees with AI: Reject |
| Reject | Accept | Overrides AI: Accept |
| Accept | Reject | Overrides AI: Reject |

The optional note is the reviewer's explanation, especially for an override.

## Package delivery

For a non-empty package, search the exact Output folder and exact Doc title before creation. If an identical Doc already exists without a receipt, record it instead of creating a duplicate. Otherwise create one native Google Doc from the approved HTML, record its ID and URL, and continue until the release envelope has no pending Docs. Send the package Teams message only after every expected Doc receipt exists.

An all-rejected WG is complete as soon as it becomes `no_action`. Do not create an output folder item, send a package message, or ask for package approval.

## Recovery

- If a release is interrupted, search by exact title and reconcile receipts before retrying. Do not create a duplicate.
- If a Teams send succeeds but recording fails, inspect the destination chat and record the real message ID; do not resend.
- A changed CSV in an open review blocks the run. Offer to finish the review or deliberately start a new batch.
- Re-running the same action with unchanged input is deterministic and preserves review tokens and decisions.
- Never use Drive trash as the first response to a failed Doc creation.
