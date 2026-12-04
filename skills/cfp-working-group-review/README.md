# CFP Working Group Review: User Guide

Installing this skill in another Harness? Start with [INSTALL.md](INSTALL.md).

This skill runs the weekly CFP working-group review inside TritonAI Harness. You do not need a terminal, a local script, n8n, or any manual file conversion after the Monday CSV upload. Harness reads the Input folders, scores submissions with pinned model types, prepares the review pages, records decisions, and runs a resident package watcher that creates approved Google Docs and sends the Teams notices.

The shared CFP Drive folder already contains an `Input` and an `Output` subfolder, and each one holds a folder per working group. The five working groups are always handled separately.

| Key | Working group | Input folder | Output folder |
|---|---|---|---|
| WG1 | AI and Health | `Input/WG1. AI and Health` | `Output/WG1. AI and Health` |
| WG2 | AI for Learning & Work | `Input/WG2. AI for Learning & Work` | `Output/WG2. AI for Learning & Work` |
| WG3 | AI to Protect Humans & Humanity | `Input/WG3. AI to Protect Humans & Humanity` | `Output/WG3. AI to Protect Humans & Humanity` |
| WG4 | AI for Discovery & Innovation | `Input/WG4. AI for Discovery & Innovation` | `Output/WG4. AI for Discovery & Innovation` |
| WG5 | AI and the Public Good | `Input/WG5. AI and the Public Good` | `Output/WG5. AI and the Public Good` |

The workflow does not connect to UCOP and does not use n8n. The source of truth each week is the CSV you export from the UCOP Excel workbooks and upload to the five Input folders.

## The Harness control surface

The skill chip, chat, and the review page are the only controls. The bundled runtime runs behind the skill; you never call it directly or manage its files.

The commands are intentionally short. Punctuation is optional.

| What you want to do | Friendly command | Also understood as | What happens |
|---|---|---|---|
| Start the week | `$cfp-working-group-review Review this week` | start, begin, kick off, run | Checks the environment, resolves the model plan, finds new Input CSVs, scores every submission, prepares the review pages, starts the package watcher, and stops at the first human gate. |
| Finish now | `$cfp-working-group-review Finish` | deliver, complete the packages, process approved packages | Runs the package watcher immediately for every approved package instead of waiting for its next cycle. `Continue` remains an alias. |
| Watch | `$cfp-working-group-review Watch` | watcher, background, watch packages, resume the watcher | Starts or repairs the resident package watcher and processes any approved package now. |
| Share review | `$cfp-working-group-review Share review` | sync, shared review, two reviewers | Connects the private state repository, publishes the current batch, and pulls the other reviewer's latest manifest and decisions. |
| Check progress | `$cfp-working-group-review Status` | progress, where are we, what's left | Reports the phase, review counts, accepted count, package state, watcher state, and any blocker for each WG. |
| Fix a stall | `$cfp-working-group-review Fix` | repair, retry safely, something failed | Diagnoses an interrupted release, missing receipt, stale generation request, or stopped watcher and reconciles it without creating duplicates. |
| Start over | `$cfp-working-group-review Start over` | new batch, fresh review, replace this week | Archives the current local working copy and begins again from the current Input CSV. Use this only after reconciling any Docs already created. |
| See the menu | `$cfp-working-group-review Help` | menu, what can you do | Shows the short command list and the next useful action. |

The normal action covers all five WGs. You do not need to name a WG, open a setup screen, enter a folder ID, enter a chat ID, or run a separate import or scoring step.

## Model consistency

Every user must score and format with the same model types. The skill never chooses a model ad hoc and never scores in the main conversation model.

- The scoring role uses the `reasoning-high` model type.
- The formatting role uses the `flash` model type.

The bundled model registry maps those model types to the required provider, model, and options. A registered high-reasoning equivalent is used only when the required scoring binding is unavailable, in the registry's fixed order. The flash type has no equivalent; if it is unavailable, the run stops as **Blocked**.

Before scoring, the skill resolves both types against the live Harness capability catalog and records the exact plan with a plan hash. Scoring and formatting run in delegated child tasks that target exactly those resolved bindings. The runtime rejects missing, unregistered, mismatched, or edited plans. [Model consistency](references/models.md) has the full contract and the concrete registry bindings.

The plan hash travels into the batch fingerprint, Status, the package manifest, and every approved package Doc, so everyone can see which model types and bindings produced the result. The skill does not keep a shared score-only cache keyed by CSV hash plus plan hash; each batch keeps its own private scoring record and plan metadata.

## What one weekly run produces

For each working group with a new CSV, the skill produces:

1. A scored batch with the AI triage visible.
2. One tokenized review page for that WG.
3. One automatic Teams new-CSV notice to Mila, sent once when the batch is prepared, with a clickable review link and the source Input folder link.
4. A complete set of binary reviewer decisions.
5. For a WG with accepted submissions, one Google Doc per accepted submission in that WG's Output folder.
6. One Teams review-complete notice to Zach when the reviewer clicks **Generate submission documents**, followed by one Teams package notice after all Doc receipts exist.

If every submission in a WG is rejected, that WG ends as `no_action`. It creates no Google Doc and sends no package notice. It still sends Zach one review-complete notice and asks for no package approval.

No Google Doc exists before every submission in its WG has been reviewed and the reviewer has generated and approved the package from the page.

## Before the first week

### Confirm the skill is available

Open the Harness skill picker and confirm that **CFP Working Group Review** appears. If it is not there, the skill folder has not been installed or Harness has not refreshed its skill list yet.

You can also invoke it explicitly by typing:

```text
$cfp-working-group-review
```

### Confirm the connectors and capabilities

In Harness, open `Settings > Plugins` and confirm:

- Google Workspace is connected with Drive read and write access.
- Microsoft 365 is connected with Teams chat read and write access.

The Google connection reads the Input folders and creates Docs in the Output folders. The Teams connection sends the new-CSV notice to Mila, the review-complete notice to Zach, and the approved package notice.

Harness also needs its model catalog to offer the `reasoning-high` and `flash` model types, and its scheduled-task capability must be available for the resident watcher. The first **Review this week** action checks the environment and reports a blocker before any external write if a required capability is missing.

### Use the built-in destinations

The skill already contains the shared Drive folder, both parent folders, all five Input folders, all five Output folders, Mila's verified Teams 1:1 chat, and Zach's test chat. Do not ask the operator for folder or chat IDs, and do not create a configuration file for a normal run.

No n8n setup is required.

## Start the week

### 1. Export one CSV per working group

For each working group:

1. Open the relevant UCOP Excel workbook.
2. Export the submissions sheet as CSV.
3. Give the file a clear name, such as `WG1 - AI and Health - 2026-11-24.csv`.
4. Upload that CSV to the matching `Input/WGx. ...` folder.
5. Keep one CSV per working group. Do not combine WGs into one file.

This upload is the only file action the operator performs. Do not rename, move, or convert reviewed files afterward.

### 2. Start the review once

In Harness, say:

```text
$cfp-working-group-review Review this week
```

From that one action, Harness:

1. Checks the Harness environment and stops before any external write if Google, Teams, a required model type, or the local runtime is not ready.
2. Resolves the scoring and formatting model types and records the exact model plan.
3. Looks in each named Input folder for a new CSV.
4. Imports a new CSV into private local state and leaves a WG with no new CSV alone.
5. Compares the latest CSV with rows already covered by an archived review batch and keeps only new rows. Matching uses the submission ID plus submitter name, or the exact proposal text. Skipped rows appear on the page as already reviewed.
6. Scores every new submission against the five criteria in delegated child tasks that target the resolved scoring model.
7. Validates the scores and prepares one review page per WG.
8. Serves the review pages and starts or refreshes the resident package watcher.
9. Shows the WG names, new-submission counts, skipped counts, review links, exact Teams messages, model plan, and notice state.
10. Sends one automatic new-CSV Teams notice per prepared WG and records its message ID. An adopted shared batch is never announced twice.

If an Input folder contains more than one plausible new CSV, Harness asks which file to use rather than guessing. If no new CSV is found, the action reports that and makes no review for that WG.

The scoring is the five-criterion, 0-2 rubric in [Scoring](references/scoring.md): five criteria for a maximum of 10 points. A total of 5 or more is an **AI Accept** recommendation. A total below 5 is an **AI Reject** recommendation. A total of 0 is a clear reject. The AI triage appears in the review page and in the final WG Doc.

Harness also adds mandatory **Manual review** flags when the Work Email is missing or not from a UC domain, when a provided Contact Email is not from a UC domain, when the Role is Student, Alumni, or another student/alumni variant, or when any of the five criteria is scored `0`. These flags do not change the score or the AI recommendation; they make the eligibility question or the missing criterion visible to Mila in the review page and in any approved WG Doc.

Rows that cannot be scored are never dropped silently. If an export shifts columns so a row has no submission ID, no submitter name, or no proposal text, Harness lists that row and the reason in a short note at the top of the WG review page. Fix the export and upload a corrected CSV, or leave the row out of the week on purpose. A wholly unreadable CSV stops the run and names the bad rows instead of producing an empty review.

The new-CSV Teams notice is sent automatically once the batch is prepared. It names the CSV, gives the new and skipped counts, and includes a clickable review URL plus the Input folder link. The device that prepared the batch sends it; a device that adopted the shared batch does not send another.

### 3. Mila reviews

Mila opens the link from Teams and sees one working group in her Harness browser. She does not receive a local file, edit a score, choose a folder, or export decisions. Her job is to validate the AI triage with one binary decision per submission.

No Google Doc can be created while any submission in that WG is awaiting review.

## The reviewer experience

### What the page shows

The page is a clean UC San Diego-branded review surface with:

- a batch summary for total submissions, AI Accept count, awaiting count, and accepted count;
- one card per submission;
- the proposed title and subtitle;
- submitter and campus context;
- declared themes;
- an expandable full proposal;
- the five AI criterion scores and rationales;
- the AI fit summary and review flags;
- an optional review note;
- neutral Reject and Accept buttons;
- a package bar at the bottom of the page.

There is no WG selector, folder picker, download control, score editor, or decision export. The page is responsive across the browser width.

### How decisions work

The buttons start white or gray. A button turns red or green only after the review server confirms that the decision was saved.

1. Select **Reject** or **Accept**.
2. The page shows `Saving...` while the decision is recorded.
3. The selected button changes color only after a successful save.
4. The status line explains whether the decision agrees with or overrides the AI recommendation.
5. The batch counters update immediately.

If a save fails, the page restores the previous state and says the decision was not saved. It does not display a false success.

The four possible results are:

| AI recommendation | Reviewer decision | Recorded result |
|---|---|---|
| Accept | Accept | Agrees with AI: Accept |
| Reject | Reject | Agrees with AI: Reject |
| Reject | Accept | Overrides AI: Accept |
| Accept | Reject | Overrides AI: Reject |

An **Accept** puts the submission into the package. A **Reject** excludes it. A rejection is not a second scoring pass; it is the reviewer's final validation of the AI triage.

The optional note is useful when the reviewer overrides the AI or wants context carried into the WG Doc. Notes save automatically after a short pause and when the field loses focus.

### Generate the documents from the bottom of the page

The package is not triggered by a calendar day or by a separate chat command. The reviewer finishes on the page.

1. The bottom bar shows how many submissions remain undecided.
2. When every submission is decided, **Generate submission documents** becomes available. It stages only accepted submissions and shows the exact accepted count, destination Output folder, and manifest hash. The same click queues a review-complete Teams notice to Zach naming the reviewer, counts, and Output folder.
3. The reviewer confirms with **Create N documents**. That click records the one package approval for that exact manifest and decision set.
4. Decisions lock at generation. The reviewer can choose **Cancel** before approval to clear the staged package and its operator notice, and unlock the decisions.
5. If no submission was accepted, the button reads **Complete with no documents**. It closes the WG as `no_action` without a Doc or package message. Zach still receives one review-complete notice.

The page polls the package state, so the bottom bar changes from ready, to requested, to approved, to complete without a refresh. The reviewer never sees or handles a manifest file.

### The package watcher

Generate and package approval both wake the resident package watcher, a dedicated Harness agent thread with Google and Teams connector access. If the immediate wake cannot be delivered, a recurring schedule checks again.

The watcher:

1. Finds pending review-complete notices and page-approved packages that still need documents.
2. Sends the review-complete notice to Zach and records its message ID.
3. Claims one package at a time so two runs cannot duplicate work.
4. Executes only the authorized release envelope.
5. Searches the exact Output folder and exact Doc title before creating anything.
6. Creates each missing native Google Doc and records its ID and URL.
7. Sends the one package Teams message only after every expected Doc receipt exists.
8. Marks the package complete and stops after every WG is complete or `no_action`.

[The resident watcher](references/watcher.md) has the exact thread prompt, schedule, claim, and recovery rules.

## Two reviewers on separate devices

The public skill repository holds code only. Review state includes proposals and emails, so it syncs through a separate private git repository, never the public skill repo and never the shared Drive tree.

- The first device prepares the batch and publishes the manifest. The second device pulls and adopts that exact batch instead of preparing a second one, and does not need to download the CSV.
- Each device verifies the manifest hash and batch fingerprint before serving the page.
- Decisions merge per submission. The newest decision wins. If both reviewers decide the same submission differently within ten minutes, the page records a conflict and document generation is blocked until a reviewer decides that submission again.
- Package approvals and Doc receipts are shared, so only one package can be approved or delivered.
- Either reviewer can generate and approve the package from their own page. The approval syncs, and the device that owns the watcher executes it.
- Exactly one device runs the package watcher. Set the other device up as review-only during **Share review**; it serves pages and records decisions but never claims a package.
- Each reviewer opens the review link served by their own device. A `review.localhost` link does not cross machines.

See [Shared Review](references/shared-review.md) for setup and failure handling.

## During the week

Use **Status** when you need a progress check:

```text
$cfp-working-group-review Status
```

For each WG, Harness reports the current phase, total and reviewed counts, how many are awaiting a decision, the accepted count, the model plan, the package state, the watcher state, and any blocker. This is the source of truth for whether a WG is ready for documents.

The normal phases are:

| Phase | Meaning |
|---|---|
| `no_csv` | No new CSV is waiting in that WG's Input folder. |
| `no_new` | The CSV has no rows beyond those already reviewed; no page is built. |
| `needs_scoring` | A CSV was imported but the private scoring record is incomplete. |
| `awaiting_review` | The review page exists but at least one submission is still undecided. |
| `ready_to_generate` | Every submission is reviewed; the reviewer should use the bottom bar. |
| `generation_requested` | The page staged a package and waits for **Create N documents**. |
| `package_approved` | The page approval exists and the watcher is creating the Docs. |
| `no_action` | Every submission was rejected; no Doc or package notice will be created. |
| `complete` | The approved package was delivered, or the WG ended as `no_action`. |

## Finish and deliver

The page drives the normal delivery. Use **Finish** when you want an immediate watcher pass, for example after an approval or when resuming a stopped watcher:

```text
$cfp-working-group-review Finish
```

The action checks every WG and runs the watcher once for each approved package. A WG with an unresolved decision stays in `awaiting_review` and names the missing submissions. A WG with reviewed decisions but no page generation stays in `ready_to_generate` and points to the bottom bar.

Staging is internal. It does not create anything in Google Drive until the page approval exists and the watcher runs.

### If every submission was rejected

The WG becomes `no_action`. There is no Doc, no package notice, and no package approval. The WG is complete.

### If at least one submission was accepted

The page shows one approval for the complete WG package, for example:

```text
Create 18 documents in Output/WG1. AI and Health.
Manifest d49217...
```

That one approval covers every accepted Doc in the WG plus the package notice. There is no approval per submission, and there is no second package approval in chat.

After approval, the watcher:

1. Searches the exact Output folder for the exact Doc title.
2. If an identical Doc already exists, records it instead of creating a duplicate.
3. Otherwise creates one native Google Doc for each accepted submission in that WG's Output folder.
4. Records each Doc ID, URL, title, folder, and content hash.
5. Sends the one package Teams message only after every expected Doc receipt exists.

The Doc title format is:

```text
WG1 - AI and Health - T01 - Amara Okafor - Sepsis alert retraining
```

Each Doc contains the submission metadata, AI score, AI recommendation, reviewer decision, validation label, score rationales, fit summary, flags, review note, full proposal, submitter context, and model plan note.

If one Doc fails, the package stops before the Teams notice. Use **Fix** to reconcile the missing Doc and resume without creating a second package or sending a premature announcement.

## Approvals and connector prompts

There is one business approval stage in a weekly cycle: the package release that creates the accepted Docs and sends the package notice for a WG. Two notices are policy-authorized and automatic: the new-CSV notice to Mila and the review-complete notice to Zach. The package approval is recorded by the review page when the reviewer clicks **Create N documents**. It is bound to the exact manifest hash and decisions hash. An all-rejected WG has no package approval because there are no Docs or package message to authorize; it still sends the review-complete notice.

An approval is bound to the exact manifest. If a decision, Doc title or content, Output folder, Teams chat, Teams message, or model plan changes, the old approval is invalid and the page must stage the revised manifest again.

Harness may also ask you to confirm each Google or Teams write at the connector layer. Those confirmations are part of the Harness security model. The skill cannot remove them, and they are not additional business approvals of the batch. The business decision happens once at the stage level; the connector confirmation executes that already-approved action.

## Troubleshooting

### The Teams link is not clickable

Use **Fix**. The review link must use a dotted host such as `http://review.localhost:8765`. A bare `localhost` or an IP address may not render as clickable in Teams.

After the link changes, Harness must prepare the review manifest again and send one new new-CSV notice. Do not reuse the old one.

### A large CSV was cut off

Harness caps tool results, and a CSV's base64 payload can exceed that cap even when the Drive file is intact. If the decoded length does not match the item's reported size, the skill stops and never imports partial bytes. On a shared review, pull the published batch instead of downloading the CSV. If this device must prepare that WG, use a bounded export or split the CSV. Do not retry through another connector server or call a connector's localhost HTTP service.

### The review page will not open

Ask for **Status** and then **Fix**. The review page is served from the current Harness review browser, not a permanent hosted site. If the reviewer is on another device, the skill needs a reachable host and network route for that device.

### A decision did not save

Check that the page came from the current review link and that the review browser is still running. Refresh the page and check status. A page whose server is unavailable will not claim that a save succeeded.

### The generation button is unavailable

The bottom bar enables generation only when every submission is decided. Finish the remaining decisions, then refresh if needed. An unapproved generation request locks decisions; choose **Cancel** in the package bar to clear it and unlock them.

### The watcher is stopped

Say `$cfp-working-group-review Watch`. It starts or repairs the watcher thread and schedule and processes any approved package now. The watcher resumes from recorded claims and receipts, so it does not create a second Doc for a submission that already has one.

### Decisions appear missing

Confirm that you are looking at the current WG batch and the latest review link. **Status** shows the batch, model plan, and review progress. Do not start over just to refresh the page.

### A Google Doc already exists

Do not create another. Use **Fix** to search the exact Output folder for the exact title, confirm the intended Doc, and record its real ID and URL. The manifest and receipts prevent duplicate creation.

### The approval no longer matches

The manifest changed after the approval was recorded. Do not reuse the old approval. Let the page stage the current manifest, show the new summary, and record one new page approval.

### A new CSV arrived during an open review

Harness will not silently replace a batch that still has open review or package work. Finish the existing review or use **Start over** deliberately after reconciling any Docs that already exist. The old local state is archived automatically.

## Privacy and retention

The private local state contains submitter names, email addresses, proposal text, AI scoring, reviewer decisions, and notes. Keep it on the user's own machine and out of the shared Drive folder.

Each review URL contains a random token. Share it only with the intended reviewer. The review page is local and token-protected, not a public authenticated portal.

## Quick checklist

### Start

- [ ] Export one CSV for each working group.
- [ ] Upload each CSV to its named Input folder.
- [ ] Make sure the model types resolve and the watcher can start.
- [ ] Say `$cfp-working-group-review Review this week` once.
- [ ] Send the automatic new-CSV notice once per WG with a new CSV and record its message ID.
- [ ] Confirm the Teams review link is clickable.

### During review

- [ ] Ask `$cfp-working-group-review Status` when needed.
- [ ] Keep the review page reachable while decisions are being made.
- [ ] Confirm Mila has decided every submission in each WG.
- [ ] Use **Generate submission documents** at the bottom of each finished page.
- [ ] Confirm the accepted count, Output folder, and manifest before **Create N documents**.
- [ ] Do not edit scores or decisions outside the review page.

### Delivery

- [ ] Confirm all-rejected WGs complete as `no_action` with no external write.
- [ ] Confirm the watcher is active and each accepted WG reaches `package_approved`.
- [ ] Run `$cfp-working-group-review Finish` if an immediate watcher pass is needed.
- [ ] Confirm only accepted submissions produced Docs.
- [ ] Confirm every Doc was recorded before the package notice was sent.
- [ ] Confirm the watcher schedule is stopped after every WG is complete or `no_action`.
