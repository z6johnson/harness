---
name: cfp-working-group-review
description: Run the UC AI CFP weekly working-group review through Harness actions, including Input intake, scoring with pinned models, review-page document generation, and approved Output Docs.
---

# CFP Working Group Review

This is a Harness-native workflow. The operator uses the skill chip, chat actions, and the review page only. Do not show Python or terminal instructions, ask the operator to run scripts, or ask them to edit local files. The bundled deterministic runtime is an implementation detail you invoke through Harness.

For the end-user walkthrough, read [README.md](README.md). Use [references/scoring.md](references/scoring.md) for the rubric, [references/models.md](references/models.md) for the pinned model contract, [references/watcher.md](references/watcher.md) for the resident watcher, [references/release-contract.md](references/release-contract.md) before external writes, and [references/harness-setup.md](references/harness-setup.md) only when the environment check reports a blocker.

## Harness actions

The skill exposes seven friendly Harness controls. The default invocation is **Start / continue review**.

| Control | Friendly command | Also understood as | Result |
|---|---|---|---|
| Start review | `$cfp-working-group-review Review this week` | start, begin, kick off, run | Checks the environment, resolves the model plan, finds new Input CSVs, scores submissions with the pinned scoring model type, prepares review pages, starts the package watcher, and advances to the first human gate. |
| Finish now | `$cfp-working-group-review Finish` | deliver, complete the packages, process approved packages | Immediately runs the watcher once for every approved package instead of waiting for its next cycle. `Continue` remains an alias. |
| Watch | `$cfp-working-group-review Watch` | watcher, background, watch packages, resume the watcher | Starts or repairs the resident package watcher and processes any approved package now. |
| Share review | `$cfp-working-group-review Share review` | sync, shared review, two reviewers, my other device | Configures the private state repository, chooses the device role (package owner or review-only), publishes the current batch, pulls the latest manifest and decisions, and reports conflicts. |
| Status | `$cfp-working-group-review Status` | progress, where are we, what's left | Reports phase, review progress, accepted count, package state, watcher state, and blockers for every WG. |
| Fix | `$cfp-working-group-review Fix` | repair, retry safely, something failed, it broke | Diagnoses an interrupted release, missing receipt, stale generation request, or stopped watcher without creating duplicates. |
| Start over | `$cfp-working-group-review Start over` | new batch, fresh review, replace this week | Archives the current local working copy and deliberately begins again from the current Input CSV. Use only after reconciling any Docs already created. |
| Help | `$cfp-working-group-review Help` | menu, what can you do | Opens a short menu of these controls and the next useful action. |

Short commands are case-insensitive and do not require punctuation. **Start review** and **Finish** both enter the same resumable workflow and determine the safe phase automatically.

Do not ask the operator to choose a working group unless they ask to limit the run. The normal action covers all five WGs.

## Start / continue behavior

1. Check the Harness environment first. Stop before any external write if Google Drive, Teams, or the required model types are missing.
2. Resolve the scoring and formatting model types against the live capability catalog. Record the exact plan before any scoring. See **Model consistency**.
3. Scan the five named Input folders for new CSV hashes and read new files through the Drive connector (see **Source access**). Store one new CSV per WG in private local state.
4. If no new CSV exists, leave that WG alone and continue based on its existing phase.
5. Compare the complete rows in the latest CSV with submissions already covered by an archived review batch. Match on submission ID plus submitter name, or on the exact proposal text, so a cumulative export only surfaces genuinely new rows. Record the skipped rows as `already reviewed in a prior batch`; an archive with no review notice or decision is marked unreviewed and never suppresses a new row.
6. For a WG that needs scoring, create the five-criterion scoring template for the new rows only, record the model plan, and score them according to [references/scoring.md](references/scoring.md). Write the completed scores privately.
7. Validate every score. Then render one review page per WG for the new rows and advance each WG to `awaiting_review`. If every row was already reviewed, report `no_new` and build no page.
8. Serve all prepared review pages from one local review server with a distinct token per WG, and start or refresh the resident package watcher.
9. Present the WG names, new-submission counts, skipped counts, exact Teams messages, manifest hashes, and model plan. Send the automatic new-CSV Teams notice to the reviewer once, record the returned message ID, and never send a duplicate for the same batch.
10. During review, make no Docs. Wait for Mila's binary decisions. She generates the package from the bottom of the review page when every submission is decided.
11. The review page stages only accepted submissions. That Generate click queues a review-complete Teams notice to the operator. The reviewer then records the one package approval against the exact manifest hash. The resident watcher sends the operator notice, executes only the approved manifest, creates each Doc, records every receipt, sends the one package Teams message, and records its ID.

The review gate is asynchronous. The watcher runs on its own schedule, so the operator does not return to chat to start a package.

## Model consistency

All users must score and format with the same model types. Never choose a model ad hoc and never score in the main conversation model.

- The scoring role uses the `reasoning-high` model type. Its required default and any registered high-reasoning equivalents are defined only in the model registry and resolved in fixed order. Use an equivalent only when the required default is unavailable.
- The formatting role uses the `flash` model type. Its required default is the only registered flash binding. If it is unavailable, stop as **Blocked**.
- Resolve both roles from the live capability catalog and record the plan in the private scoring record before scoring. The plan includes the rubric version, prompt versions, concrete provider/model bindings, and a plan hash.
- Score each WG in one delegated child task whose target is exactly the resolved scoring binding. Produce title and subtitle text in a separate delegated child task whose target is exactly the resolved formatting binding. Do not let either child choose another model or inherit the parent's model.
- Validate and merge the child outputs in the parent. The runtime rejects a scoring record with no plan, an unregistered binding, a rubric mismatch, or a plan that differs from the batch.
- Never edit a recorded plan to make a batch pass. A changed plan requires a deliberate new batch, and every user sees the resolved plan in Status and in each approved Doc.

Concrete model IDs live only in the bundled model registry and [references/models.md](references/models.md). Skill prompts refer to the model types, not literal model names.

The skill does not keep a shared score-only cache keyed by CSV hash plus plan hash. Each batch keeps its own private scoring record and plan metadata.

## Package watcher

The watcher is a dedicated Harness agent thread with normal Google and Teams connector access, plus a recurring schedule. It is not a shell daemon and never handles OAuth tokens directly.

1. Start one watcher thread for the review cycle with the prompt in [references/watcher.md](references/watcher.md).
2. In that thread, create a recurring Harness scheduled task every 60 seconds, bound to the watcher thread, using the same watcher prompt. Record the watcher thread and schedule IDs through the bundled watcher registration.
3. The watcher scans for pending review-complete notices and approved packages. It sends any pending notice to the operator's Teams chat and records the message ID before package work.
4. The watcher claims one package at a time, executes only the authorized release envelope, creates the Google Docs, records each Doc, sends the package notice, and marks the watch complete.
5. A Generate or package approval also attempts an immediate best-effort wake of the watcher thread. If the wake cannot be delivered, the next scheduled cycle picks up the same work.
6. Stop and delete the watcher schedule after every WG is complete or `no_action`.

The watcher must never create a Doc without a matching page approval, never send the package notice before every Doc receipt exists, and never create a second Doc for a submission that already has a receipt. It may resume a failed package from its recorded receipts.

## UI-only operating rules

- The skill chip, chat, and review page are the control surface. Never tell the user to open a terminal, run Python, paste an instruction to execute locally, or manage state files.
- Use Google and Teams connector tools for external reads and writes. Use the bundled runtime for deterministic parsing, scoring validation, rendering, approvals, and receipts.
- Do not expose local paths, script names, hashes as homework, or raw JSON unless the operator asks for audit detail.
- Show concise UI-friendly summaries: WG, phase, submission count, awaiting count, accepted count, destination, watcher state, and the next action.
- Keep the five WGs separate. Each has its own CSV, scores, review token, decisions, package, watcher claim, and Teams message.
- Use the built-in workspace map. It contains all ten Drive folder IDs and Mila's verified 1:1 chat. Never ask for folder IDs or chat IDs.
- Score every submission before review. Use five criteria, 0-2 each, for 10 points. `total >= 5` is AI Accept; below `5` is AI Reject. The reviewer never edits scores.
- Always keep the automatic `Manual review:` flags for a missing or non-UC Work Email, a provided non-UC Contact Email, a Student/Alumni role, or any criterion scored `0`. These flags do not change the AI total or the AI recommendation. They must remain visible in the review page and the package Doc.
- A submission enters a package only when Mila selects Accept. Reject means no Doc, regardless of the AI score.
- The one package approval is recorded by the review page and bound to the exact manifest hash and decisions hash. Do not ask for a second package approval in chat.
- The release authorization check is not an external write. Execute only its returned actions.
- Never create a decision CSV or ask the reviewer to manipulate files. The reviewer only selects Reject or Accept, may add a note, and uses the bottom Generate control when every submission is decided.
- Keep review tokens, decisions, proposals, and submitter details private. Private local state never belongs in the shared Drive folder.

## Shared review across devices

Two reviewers can work one batch from separate devices through a private git state repository. The public skill repository contains code only; review state contains submitter data and must never be committed there. Use a separate private repository and follow [references/shared-review.md](references/shared-review.md).

- The first device prepares the batch and publishes the exact review manifest. The other device pulls and adopts that batch instead of preparing a second one.
- Each device verifies the review manifest hash and the batch fingerprint before serving the page.
- Decisions merge per submission. The newest decision wins, and divergent decisions within ten minutes become a visible conflict that blocks package generation on every device until resolved.
- Either device can stage and approve the package. The approval syncs immediately; the package is executed once.
- Adoption of a different shared batch is automatic when the local batch is already complete or `no_action`; the finished copy is archived under `history/`. Status reports `batch_origin`, the review URL, the review manifest hash, and the device's watcher role, thread, and schedule.
- Exactly one device owns the package watcher. Configure the other device as review-only when its sync is set up; a review-only device serves the page and records decisions but never claims, creates Docs, or sends the package notice.
- Each device serves its own local page. Share the link for the device that reviewer is using; a `review.localhost` URL does not cross machines.

## Source access

Read submissions only through the Google Drive connector. This applies to every CSV in the five Input folders and to every verification read of an Output folder.

- List a WG Input folder with `googleworkspace_drive_search` scoped to that folder's ID, then fetch a chosen file's bytes with `googleworkspace_drive_content_get`. Confirm identity with `googleworkspace_drive_item_get` when the search result is ambiguous.
- Never use browser automation to reach Drive. Do not open Drive in the Harness preview or any other browser, do not scrape a Drive page, and do not ask the operator to download a CSV and upload it again. The connector is the only supported source path.
- Never retype, summarize, or reconstruct CSV payloads by hand. The bytes must come from the connector into the bundled runtime, unchanged.
- `googleworkspace_drive_content_get` returns file content base64-encoded. Decode it with the bundled runtime, write the decoded bytes to the WG inbox in private local state, then verify before intake: the decoded length matches the item's reported `size`, and the bytes decode as UTF-8 with a cp1252 fallback for older Excel exports. Stop and report a mismatch instead of importing a truncated or garbled file.
- A large CSV can exceed the Harness tool-result cap even though the Drive item is intact. If the base64 payload is cut or the decoded length is short, do not retry through another connector server, do not call a connector's localhost HTTP service, and never import partial bytes. On a shared review, pull and adopt the published batch, which needs no CSV read. Otherwise report `blocked_large_csv` and ask for a bounded export or a split file.
- Compare the SHA-256 of the decoded file against the batch fingerprint, so an unchanged CSV is never re-scored and a changed CSV in an open review blocks the run as described in **Recovery**.
- If Drive content read is unavailable or denied, report a **Blocked** environment and stop before any external write.
- Folder IDs and names come from the built-in workspace map. Never ask the operator for an ID, a share link, or a file path.

## Review page

The reviewer clicks the Teams link and sees one WG per page. The page shows the AI triage, five criterion scores and rationales, fit summary, flags, and full proposal.

Decisions:

| AI recommendation | Reviewer decision | Recorded result |
|---|---|---|
| Accept | Accept | Agrees with AI: Accept |
| Reject | Reject | Agrees with AI: Reject |
| Reject | Accept | Overrides AI: Accept |
| Accept | Reject | Overrides AI: Reject |

The optional note is the reviewer's explanation, especially for an override.

At the bottom of the page, **Generate submission documents** becomes available only when every submission is decided. It stages only accepted submissions and shows the exact accepted count, destination Output folder, and manifest hash. The same click queues a review-complete Teams notice to Zach, naming the reviewer, counts, and Output folder. The reviewer confirms with **Create N documents**. That click records the one package approval. Decisions lock at that point; **Cancel** before approval clears the staged package and its operator notice, and unlocks them.

If no submission was accepted, the control reads **Complete with no documents**. It closes the WG as `no_action` without creating a Doc or sending a package message. It still queues the review-complete notice to Zach and asks for no package approval.

## Package delivery

For a non-empty approved package, the watcher searches the exact Output folder and exact Doc title before creation. If an identical Doc already exists without a receipt, it records it instead of creating a duplicate. Otherwise it creates one native Google Doc from the approved HTML, records its ID and URL, and continues until the release envelope has no pending Docs. It sends the package Teams message only after every expected Doc receipt exists.

An all-rejected WG is complete as soon as it becomes `no_action`. Do not create an output folder item, send a package message, or ask for package approval.

## Recovery

- If the watcher is stopped, start it again with **Watch**; it resumes from recorded claims and receipts.
- If a release is interrupted, search by exact title and reconcile receipts before retrying. Do not create a duplicate.
- If a Teams send succeeds but recording fails, inspect the destination chat and record the real message ID; do not resend.
- A new-CSV notice is sent once per batch by the device that prepared it. If the batch was adopted from shared state, do not send another notice. A review-complete notice is sent once by the package-owning device.
- If an unapproved generation request is stale, cancel it from the review page or use **Fix** to clear it before changing a decision.
- A changed CSV in an open review blocks the run. Offer to finish the review or deliberately start a new batch.
- Re-running the same action with unchanged input is deterministic and preserves review tokens, decisions, approvals, and receipts.
- Never use Drive trash as the first response to a failed Doc creation.
