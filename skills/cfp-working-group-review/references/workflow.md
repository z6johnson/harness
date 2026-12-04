# Weekly Workflow

## Operating shape

The operator uses friendly Harness controls into one resumable workflow: **Review this week** to start or continue, **Finish** to run an immediate watcher pass, and **Watch** to start or repair the resident watcher. The run starts by checking the environment and looking for new CSVs in the five Input folders. It ends with either a no-action result for an all-rejected working group or approved Google Docs in that WG's Output folder.

```text
UCOP Excel --manual export and upload--> Input/WGx. <WG name> CSV
                                                    |
                                                    v
                              Review this week
           environment check + model plan + Input scan + scoring
                                                    |
                                                    v
                                   one review page per WG
                                                    |
                                   automatic Teams notice to Mila
                                                    |
                                                    v
                                         Mila Accept / Reject
                                                    |
                             bottom of page: Generate submission documents
                                                    |
                                          Create N documents
                                  (page records the package approval)
                                                    |
                           +------------------------+------------------------+
                           |                                                 |
                    all rejected                                       has accepted
             no_action: complete                            resident watcher creates Docs
                                                                             |
                                                                             v
                                             accepted Google Docs in Output + one Teams notice
```

## Roles

- The operator exports the Monday CSVs and invokes the Harness action; the skill sends the new-CSV notice automatically.
- Mila opens the review link, selects Accept or Reject, and uses the bottom package control when every submission is decided. She does not edit scores, choose folders, or export decisions.
- The skill checks the environment, resolves and records the model plan, reads the Input folders, scores submissions in delegated child tasks, validates decisions, and prepares pages.
- The resident watcher, a dedicated Harness agent thread with Google and Teams connector access, executes only page-approved packages and records every external result.
- The same skill works in Mila's Harness when Google Workspace and Microsoft 365 are connected. It does not call n8n. All Drive folder IDs and her review chat are built in.

## Five working groups

| Key | Code | Name |
|---|---|---|
| `wg1` | WG1 | AI and Health |
| `wg2` | WG2 | AI for Learning & Work |
| `wg3` | WG3 | AI to Protect Humans & Humanity |
| `wg4` | WG4 | AI for Discovery & Innovation |
| `wg5` | WG5 | AI and the Public Good |

Each WG keeps its own CSV, scores, review page, decisions, package manifest, page approval, Docs, watcher claim, and Teams notice. The shared review browser uses a different token for each WG.

## Start: one Harness action

1. The operator exports each UCOP Excel sheet to CSV and uploads it to the matching named Input folder.
2. The operator invokes `$cfp-working-group-review Review this week`.
3. Harness checks the environment, including Google Drive, Teams, the required model types, and the local runtime.
4. Harness resolves the `reasoning-high` scoring type and the `flash` formatting type against the live capability catalog. It records the exact plan and plan hash before scoring.
5. Harness scans the Input folders for new CSV hashes and imports each new CSV into private local state.

   Folder listing and file bytes come from the Google Drive connector (`googleworkspace_drive_search`, then `googleworkspace_drive_content_get`). Never open Drive in a browser to read a CSV, never scrape a Drive page, and never ask the operator to download and re-upload a file the connector can read. Decode the returned base64, verify the byte length against the item size, and import the decoded CSV unchanged.

6. Harness compares the latest CSV with rows already covered by an archived review batch. A row is carried over when its submission ID and submitter name match a prior batch, or when its proposal text is identical. Carried rows are listed on the page as `already reviewed in a prior batch` and are not scored again. Archived batches with no review notice or decision are marked unreviewed and do not suppress rows.
7. Harness scores every new submission in a delegated child task whose target is exactly the resolved scoring binding. A separate delegated child task with the exact formatting binding produces each title and subtitle.
8. Harness validates every score against the recorded plan and renders one review page per WG for the new rows.
9. Prepared WGs advance to `awaiting_review`. A WG whose CSV contains only rows that were already reviewed reports `no_new` and gets no review page.
10. Harness starts the review browser and the resident watcher, sends one automatic new-CSV Teams notice per prepared WG, records each message ID, and presents the WG summaries, new-submission counts, skipped counts, review links, Teams messages, model plan, and notice state.

The review browser stays local and remains available while Mila works. Review URLs contain random tokens. Share a token only with its intended reviewer.

## During review

The page saves each decision as soon as Mila selects Accept or Reject. Notes save automatically. Buttons start neutral and change to green or red only after the server confirms the save.

The AI recommendation remains visible, while the review record says whether Mila agreed or overrode it:

- `Agrees with AI: Accept`
- `Agrees with AI: Reject`
- `Overrides AI: Accept`
- `Overrides AI: Reject`

No Google Doc may be created until every submission in that WG has one of those two decisions and the reviewer approves the package from the page.

## Finish: generate and approve on the page

There is no calendar-day package trigger. Delivery begins at the bottom of the WG review page.

1. When every submission is decided, **Generate submission documents** becomes available. It stages a Google Doc payload for every accepted submission and writes the exact manifest.
2. The page shows the accepted count, destination Output folder, and manifest hash.
3. The reviewer confirms with **Create N documents**. That click records the one package approval and locks the decisions.
4. If there are no accepted submissions, the control reads **Complete with no documents**. The WG becomes `no_action`; no Doc, package notice, or approval is produced.
5. The page approval wakes the resident watcher. The watcher searches before each create, creates only the accepted Docs, records every Doc ID and URL, then sends the one package Teams notice and records its ID.
6. **Status** shows complete for every WG: either recorded Docs and a package notice, or `no_action`.

The page approval is one business decision per WG, bound to the manifest hash and decisions hash. Harness connector security may still ask for a confirmation on each external write. Those confirmations execute the already-approved manifest; they are not new package decisions.

Use **Finish** when an approved package needs an immediate watcher pass instead of waiting for the next scheduled cycle. Use **Watch** to start or repair the watcher itself.

## Phases

| Phase | Meaning |
|---|---|
| `no_csv` | No new CSV is waiting in that WG's Input folder. |
| `no_new` | The CSV exists, but every row was already reviewed in a prior batch; no page is built. |
| `needs_scoring` | A CSV exists but the private scoring record is incomplete or invalid. |
| `awaiting_review` | At least one submission is still undecided. |
| `ready_to_generate` | Every submission is decided; the bottom page control has not staged a package. |
| `generation_requested` | The page staged a manifest and waits for **Create N documents**. |
| `package_approved` | The page approval exists; the watcher owns delivery. |
| `no_action` | Every submission was rejected; no external write is produced. |
| `complete` | The approved package was delivered, or the WG ended as `no_action`. |

## Private local state

The skill keeps a private working copy of each weekly batch: the normalized submissions, model plan, scores, decisions, review page, package payloads, approvals, watcher claims, and receipts. The operator does not manage this state.

The state directory contains proposal and submitter data. Keep it on the user's own machine with private permissions and exclude it from any package sent to a working group. Do not add a shared score-only cache keyed by CSV hash plus plan hash; each batch keeps its own scoring record and plan metadata.

## Completion rules

- A WG with no new CSV is left unchanged.
- A WG with an undecided submission cannot generate a package.
- A WG with no accepted submissions completes as `no_action` with no external write.
- A WG with accepted submissions cannot create Docs without one matching page approval.
- A package notice cannot be sent until every expected Doc receipt exists.
- Repeating an action with unchanged input preserves tokens, decisions, approvals, and receipts.
- The watcher stops and its schedule is removed after every WG is complete or `no_action`.
