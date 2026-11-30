# CFP Working Group Review: User Guide

Installing this skill in another Harness? Start with [INSTALL.md](INSTALL.md).

This skill runs the weekly CFP working-group review inside TritonAI Harness. You do not need a terminal, Python, n8n, or any manual file conversion after the Monday CSV upload. Harness reads the Input folders, scores submissions, prepares the review pages, records decisions, creates approved Google Docs, and sends the Teams notices.

The shared Drive folder is:

<https://drive.google.com/drive/folders/1HAfbAmvKTD2mxyOKo9HBbOIGKApUmeFy>

Within that folder, every working group has its own `Input` and `Output` subfolder. The five working groups are always handled separately.

| Key | Working group | Input folder | Output folder |
|---|---|---|---|
| WG1 | AI and Health | `Input/WG1. AI and Health` | `Output/WG1. AI and Health` |
| WG2 | AI for Learning & Work | `Input/WG2. AI for Learning & Work` | `Output/WG2. AI for Learning & Work` |
| WG3 | AI to Protect Humans & Humanity | `Input/WG3. AI to Protect Humans & Humanity` | `Output/WG3. AI to Protect Humans & Humanity` |
| WG4 | AI for Discovery & Innovation | `Input/WG4. AI for Discovery & Innovation` | `Output/WG4. AI for Discovery & Innovation` |
| WG5 | AI and the Public Good | `Input/WG5. AI and the Public Good` | `Output/WG5. AI and the Public Good` |

The workflow does not connect to UCOP and does not use n8n. The source of truth each week is the CSV you export from the UCOP Excel workbooks and upload to the five Input folders.

## The Harness control surface

The skill chip and chat are the only controls. The bundled review engine runs behind the skill; you never call it directly or manage its files.

The commands are intentionally short. Punctuation is optional.

| What you want to do | Friendly command | Also understood as | What happens |
|---|---|---|---|
| Start the week | `$cfp-working-group-review Review this week` | start, begin, kick off, run | Checks the environment, finds new Input CSVs, scores every submission, prepares the review pages, and stops at the first human gate. |
| Continue after review | `$cfp-working-group-review Continue` | resume, keep going, next | Resumes the same workflow and stages or delivers packages once every submission is decided. |
| Check progress | `$cfp-working-group-review Status` | progress, where are we, what's left | Reports the phase, review counts, accepted count, package state, and any blocker for each WG. |
| Fix a stall | `$cfp-working-group-review Fix` | repair, retry safely, something failed | Diagnoses an interrupted send or Doc creation and reconciles it without creating duplicates. |
| Start over | `$cfp-working-group-review Start over` | new batch, fresh review, replace this week | Archives the current local working copy and begins again from the current Input CSV. Use this only after reconciling any Docs already created. |
| See the menu | `$cfp-working-group-review Help` | menu, what can you do | Shows the short command list and the next useful action. |

The normal action covers all five WGs. You do not need to name a WG, open a setup screen, enter a folder ID, enter a chat ID, or run a separate import or scoring step.

## What one weekly run produces

For each working group with a new CSV, the skill produces:

1. A scored batch with the AI triage visible.
2. One tokenized review page for that WG.
3. One Teams review notice, sent after the review-stage approval, with a clickable review link and the source Input folder link.
4. A complete set of binary reviewer decisions.
5. For a WG with accepted submissions, one Google Doc per accepted submission in that WG's Output folder.
6. One Teams package notice, sent after the package approval, with a link to the WG's Output folder.

If every submission in a WG is rejected, that WG ends as `no_action`. It creates no Google Doc, sends no package notice, and asks for no package approval.

No Google Doc exists before every submission in its WG has been reviewed.

## Before the first week

### Confirm the skill is available

Open the Harness skill picker and confirm that **CFP Working Group Review** appears. If it is not there, the skill folder has not been installed or Harness has not refreshed its skill list yet.

You can also invoke it explicitly by typing:

```text
$cfp-working-group-review
```

### Confirm the two connectors

In Harness, open `Settings > Plugins` and confirm:

- Google Workspace is connected with Drive read and write access.
- Microsoft 365 is connected with Teams chat read and write access.

The Google connection reads the Input folders and creates Docs in the Output folders. The Teams connection sends the approved review and package notices.

### Use the built-in destinations

The skill already contains the shared Drive folder, both parent folders, all five Input folders, all five Output folders, Mila's verified Teams 1:1 chat, and Zach's test chat. Do not ask the operator for folder or chat IDs, and do not create a configuration file for a normal run.

No n8n setup is required.

## Monday: start the week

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

1. Checks the Harness environment and stops before any external write if Google or Teams is not ready.
2. Looks in each named Input folder for a new CSV.
3. Imports a new CSV into private local state and leaves a WG with no new CSV alone.
4. Scores every complete submission against the five criteria.
5. Validates the scores and prepares one review page per WG.
6. Starts the review browser for every prepared WG.
7. Shows the WG names, submission counts, review links, exact Teams messages, and approval summaries.
8. Asks for one review-stage approval per WG before sending its Teams review notice.

If an Input folder contains more than one plausible new CSV, Harness asks which file to use rather than guessing. If no new CSV is found, the action reports that and makes no review for that WG.

The scoring is the five-criterion, 0-2 rubric in [Scoring](references/scoring.md): five criteria for a maximum of 10 points. A total of 5 or more is an **AI Accept** recommendation. A total below 5 is an **AI Reject** recommendation. A total of 0 is a clear reject. The AI triage appears in the review page and in the final WG Doc.

Harness also adds mandatory **Manual review** flags when the Work Email is missing or not from a UC domain, when a provided Contact Email is not from a UC domain, when the Role is Student, Alumni, or another student/alumni variant, or when any of the five criteria is scored `0`. These flags do not change the score or the AI recommendation; they make the eligibility question or the missing criterion visible to Mila in the review page and in any approved WG Doc.

Rows that cannot be scored are never dropped silently. If an export shifts columns so a row has no submission ID, no submitter name, or no proposal text, Harness lists that row and the reason in a short note at the top of the WG review page. Fix the export and upload a corrected CSV, or leave the row out of the week on purpose. A wholly unreadable CSV stops the run and names the bad rows instead of producing an empty review.

Nothing is sent to Mila until the review-stage approval has been recorded. The Teams review notice contains the WG code, submission count, a clickable review URL, and the Input folder link.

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
- neutral Reject and Accept buttons.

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

An **Accept** puts the submission into the Friday package. A **Reject** excludes it from the package. A rejection is not a second scoring pass; it is the reviewer's final validation of the AI triage.

The optional note is useful when the reviewer overrides the AI or wants context carried into the WG Doc. Notes save automatically after a short pause and when the field loses focus.

### Finishing the review

The page shows how many submissions remain. The package cannot be staged until that count reaches zero. Refreshing the page reloads the saved server decisions; decisions are not stored only in the browser.

The review page must remain reachable while review is active. Closing the Harness review viewer does not delete decisions, but it can make the page unreachable until the review browser is started again.

## During the week

Use **Status** when you need a progress check:

```text
$cfp-working-group-review Status
```

For each WG, Harness reports the current phase, total and reviewed counts, how many are awaiting a decision, the accepted count, the package state, and any blocker. This is the source of truth for whether a WG is ready for Friday.

The normal phases are:

| Phase | Meaning |
|---|---|
| `no_csv` | No new CSV is waiting in that WG's Input folder. |
| `awaiting_review` | The review page exists but at least one submission is still undecided. |
| `ready_for_package` | Every submission is reviewed and at least one was accepted. |
| `no_action` | Every submission was rejected; no Doc or package notice will be created. |
| `complete` | The approved package was delivered, or the WG ended as `no_action`. |

## Friday: finish and deliver

After Mila has completed the review, continue the same workflow:

```text
$cfp-working-group-review Continue
```

The action checks every WG and automatically stages the package for each fully reviewed batch. A WG with an unresolved decision stops at `awaiting_review` and names the missing submissions. A WG with accepted submissions advances to `ready_for_package`.

Staging is internal. It does not create anything in Google Drive.

### If every submission was rejected

The WG becomes `no_action`. There is no Doc, no package notice, and no package approval. The WG is complete.

### If at least one submission was accepted

Harness shows one approval for the complete WG package, for example:

```text
Release the WG1 package: create 18 Google Docs in the WG1 Output folder,
then send one Teams package message to Mila's 1:1 chat.
Manifest d49217...
```

Confirm the WG, accepted Doc count, destination folder, chat, and exact message. That one approval covers every accepted Doc in the WG plus the package notice. There is no approval per submission.

After approval, Harness:

1. Searches the exact Output folder for the exact Doc title.
2. If an identical Doc already exists, records it instead of creating a duplicate.
3. Otherwise creates one native Google Doc for each accepted submission in that WG's Output folder.
4. Records each Doc ID, URL, title, folder, and content hash.
5. Sends the one package Teams message only after every expected Doc receipt exists.

The Doc title format is:

```text
WG1 - AI and Health - T01 - Amara Okafor - Sepsis alert retraining
```

Each Doc contains the submission metadata, AI score, AI recommendation, reviewer decision, validation label, score rationales, fit summary, flags, review note, full proposal, and submitter context.

If one Doc fails, the package stops before the Teams notice. Use **Fix** to reconcile the missing Doc and resume without creating a second package or sending a premature announcement.

## Approvals and connector prompts

There are two business approval stages in a weekly cycle:

1. The review notice that sends the review link for a WG.
2. The package release that creates the accepted Docs and sends the package notice for a WG.

Each stage gets exactly one business approval per WG. An all-rejected WG has no package approval because there are no external actions to authorize.

An approval is bound to the exact manifest. If a decision, Doc title or content, Output folder, Teams chat, Teams message, or review URL changes, the old approval is invalid and Harness must present the revised manifest once for a new approval.

Harness may also ask you to confirm each Google or Teams write at the connector layer. Those confirmations are part of the Harness security model. The skill cannot remove them, and they are not additional business approvals of the batch. The business decision happens once at the stage level; the connector confirmation executes that already-approved action.

## Troubleshooting

### The Teams link is not clickable

Use **Fix**. The review link must use a dotted host such as `http://review.localhost:8765`. A bare `localhost` or an IP address may not render as clickable in Teams.

After the link changes, Harness must prepare the review manifest again and ask for a new review-message approval.

### The review page will not open

Ask for **Status** and then **Fix**. The review page is served from the current Harness review browser, not a permanent hosted site. If the reviewer is on another device, the skill needs a reachable host and network route for that device.

### A decision did not save

Check that the page came from the current review link and that the review browser is still running. Refresh the page and check status. A page whose server is unavailable will not claim that a save succeeded.

### Decisions appear missing

Confirm that you are looking at the current WG batch and the latest review link. **Status** shows the batch and review progress. Do not start over just to refresh the page.

### The package is blocked

The status names the submissions that are still undecided. Open the same review link and finish those decisions. No Doc can be created until the whole WG is complete.

### A Google Doc already exists

Do not create another. Use **Fix** to search the exact Output folder for the exact title, confirm the intended Doc, and record its real ID and URL. The manifest and receipts prevent duplicate creation.

### The approval no longer matches

The manifest changed after the approval was recorded. Do not reuse the old approval. Let Harness prepare the current manifest, show the new summary, and ask for one new approval.

### A new CSV arrived during an open review

Harness will not silently replace a batch that still has open review or package work. Finish the existing review or use **Start over** deliberately after reconciling any Docs that already exist. The old local state is archived automatically.

## Privacy and retention

The private local state contains submitter names, email addresses, proposal text, AI scoring, reviewer decisions, and notes. Keep it on the user's own machine and out of the shared Drive folder.

Each review URL contains a random token. Share it only with the intended reviewer. The review page is local and token-protected, not a public authenticated portal.

## Quick checklist

### Monday

- [ ] Export one CSV for each working group.
- [ ] Upload each CSV to its named Input folder.
- [ ] Say `$cfp-working-group-review Review this week` once.
- [ ] Approve the review notice for each WG with a new CSV.
- [ ] Confirm the Teams review link is clickable.

### During the week

- [ ] Ask `$cfp-working-group-review Status` when needed.
- [ ] Keep the review page reachable while decisions are being made.
- [ ] Confirm Mila has decided every submission in each WG.
- [ ] Do not edit scores or decisions outside the review page.

### Friday

- [ ] Say `$cfp-working-group-review Continue`
- [ ] Confirm all-rejected WGs need no further action.
- [ ] Approve one package per WG with accepted submissions.
- [ ] Confirm only accepted submissions produced Docs.
- [ ] Confirm every Doc was recorded before the package notice was sent.
