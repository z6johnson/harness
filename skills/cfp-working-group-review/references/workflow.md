# Weekly Workflow

## Operating shape

The operator uses two friendly entry points into one resumable Harness workflow: **Review this week** and **Continue**. It starts by checking the environment and looking for new CSVs in the five Input folders. It ends with either a no-action result for an all-rejected working group or approved Google Docs in that WG's Output folder.

```text
UCOP Excel --manual export and upload--> Input/WGx. <WG name> CSV
                                                    |
                                                    v
                              Review this week / Continue
                          environment check + Input scan + scoring
                                                    |
                                                    v
                                   one review page per WG
                                                    |
                                         review-stage approval
                                                    |
                                                    v
                                         Mila Accept / Reject
                                                    |
                                         same action resumed
                                                    |
                           +------------------------+------------------------+
                           |                                                 |
                    all rejected                                       has accepted
                    no_action: stop                              package manifest + approval
                                                                             |
                                                                             v
                                             accepted Google Docs in Output + one Teams notice
```

## Roles

- The operator exports the Monday CSVs, invokes the Harness action, and approves each external stage.
- Mila opens the review link and selects Accept or Reject. She does not edit scores, choose folders, or export decisions.
- The skill checks the environment, reads the Input folders, scores submissions, validates decisions, prepares packages, and records every external result.
- The same skill works in Mila's Harness when Google Workspace and Microsoft 365 are connected. It does not call n8n. All Drive folder IDs and her review chat are built in.

## Five working groups

| Key | Code | Name |
|---|---|---|
| `wg1` | WG1 | AI and Health |
| `wg2` | WG2 | AI for Learning & Work |
| `wg3` | WG3 | AI to Protect Humans & Humanity |
| `wg4` | WG4 | AI for Discovery & Innovation |
| `wg5` | WG5 | AI and the Public Good |

Each WG keeps its own CSV, scores, review page, decisions, package manifest, approval, Docs, and Teams notice. The shared review browser uses a different token for each WG.

## Monday: one Harness action

1. The operator exports each UCOP Excel sheet to CSV and uploads it to the matching named Input folder.
2. The operator invokes `$cfp-working-group-review Review this week`.
3. Harness checks the environment, scans the Input folders for new CSV hashes, and imports each new CSV into private local state.

   Folder listing and file bytes come from the Google Drive connector (`googleworkspace_drive_search`, then `googleworkspace_drive_content_get`). Never open Drive in a browser to read a CSV, never scrape a Drive page, and never ask the operator to download and re-upload a file the connector can read. Decode the returned base64, verify the byte length against the item size, and import the decoded CSV unchanged.
4. Harness scores every complete submission against the five 0-2 criteria and validates every score object.
5. Harness renders one review page per WG and advances each prepared WG to `awaiting_review`.
6. Harness starts the review browser and presents the WG summaries, review links, Teams messages, and one review-stage approval per WG.

The review browser stays local and remains available while Mila works. Review URLs contain random tokens. Share a token only with its intended reviewer.

## During review

The page saves each decision as soon as Mila selects Accept or Reject. Notes save automatically. Buttons start neutral and change to green or red only after the server confirms the save.

The AI recommendation remains visible, while the review record says whether Mila agreed or overrode it:

- `Agrees with AI: Accept`
- `Agrees with AI: Reject`
- `Overrides AI: Accept`
- `Overrides AI: Reject`

No Google Doc may be created until every submission in that WG has one of those two decisions.

## Friday: resume the same action

1. After review is complete, the operator invokes `$cfp-working-group-review Continue`.
2. For each fully reviewed WG, the action stages a Google Doc payload for every accepted submission.
3. If there are no accepted submissions, the WG becomes `no_action`. No Doc, no package notice, and no package approval are produced.
4. If there are accepted submissions, the operator approves the exact package manifest once.
5. Harness searches before each create, creates only the accepted Docs, records every Doc ID and URL, then sends the one package Teams notice and records its ID.
6. **Status** shows complete for every WG: either recorded Docs and a package notice, or `no_action`.

The full package approval is one business decision per WG. Harness connector security may still ask for a confirmation on each external write. Those confirmations execute the already-approved manifest; they are not new package decisions.

## Private local state

The skill keeps a private working copy of each weekly batch: the normalized submissions, scores, decisions, review page, package payloads, approvals, and receipts. The operator does not manage this state.

The state directory contains proposal and submitter data. Keep it on the user's own machine with private permissions and exclude it from any package sent to a working group.

## Completion rules

- A WG with no new CSV is left unchanged.
- A WG with an undecided submission cannot stage a package.
- A WG with no accepted submissions completes as `no_action` with no external write.
- A WG with accepted submissions cannot create Docs without one matching package approval.
- A package notice cannot be sent until every expected Doc receipt exists.
- Repeating an action with unchanged input preserves tokens, decisions, approvals, and receipts.
