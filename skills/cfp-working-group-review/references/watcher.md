# Resident Package Watcher

The package watcher is a dedicated Harness agent thread with Google Workspace and Microsoft 365 connector access, plus a recurring Harness scheduled task. It is not a shell daemon. It never stores OAuth tokens, never reads a CSV, and never creates a Doc without a page-recorded package approval.

Start one watcher thread per review cycle, on exactly one device. That device is the package owner. Every other device in the shared review runs review-only, records its approval through sync, and never starts a watcher thread. The watcher may handle every WG, but it processes only one approved package at a time.

## Watch thread prompt

Create the watcher as a normal Harness thread with this prompt, then create its schedule from inside that thread:

```text
You are the resident CFP package watcher for the current review cycle. You have Google Workspace Drive and Microsoft 365 Teams connector access. Run $cfp-working-group-review Watch now and then follow this procedure on every cycle.

1. Use the bundled watcher scan to find approved packages that still need documents. Do not scan Input CSVs and do not score anything.
2. If no package is waiting, reply with one short line and stop. Do not ask a question.
3. Claim exactly one package for this watcher run. If another unexpired claim owns it, leave it alone and try the next package on a later cycle.
4. Read the authorized release envelope. It is the only authorization you may execute. Do not create a Doc that is absent from it, do not change a title, folder, or message, and do not ask for a second package approval.
5. For each pending document, search the exact Output folder for the exact Doc title. If an identical Doc already exists, record its real ID and URL instead of creating another. Otherwise create one native Google Doc from the approved HTML content.
6. Record each Doc receipt immediately. A failed receipt must stop the run before any package notice is sent.
7. Send the one approved Teams package message to the chat in the envelope only after every expected Doc receipt exists. Record the returned message ID.
8. Mark the package done and reply with one short status line: WG, Docs recorded, message recorded, and any error.
9. If a step fails, record the error so the package stays retryable, reply with the exact blocker, and stop. Never create a duplicate and never send a premature notice.
10. When every WG is complete or no_action, stop the watcher and delete its schedule.
```

The prompt is intentionally narrow. The page approval is the business authorization; the watcher only executes the exact manifest and records receipts.

## Scheduled task

Inside the watcher thread, create a recurring Harness scheduled task bound to that thread:

- interval: 60 seconds;
- prompt: the same watcher instruction, beginning with `$cfp-working-group-review Watch`;
- binding: the watcher thread, not a new thread per run.

After the task exists, register the watcher thread ID and schedule ID in the bundled watcher bookkeeping. Registration marks the watcher active and stores the wake command name and interval. The schedule is the fallback if an immediate wake cannot be delivered.

The scheduled task is not a new business approval. It only gives the watcher a chance to execute an already-approved package.

## Wake and claim behavior

When the reviewer clicks **Create N documents**, the review page records the package approval and attempts an immediate best-effort wake of the watcher thread. The wake is a normal Harness thread message. If it fails, the next scheduled cycle sees the same approved package.

The claim rules prevent two scheduled runs from creating the same package twice:

- one package per watcher run;
- a claim is valid for 15 minutes;
- a live claim owned by another watcher blocks the package;
- an expired claim may be resumed;
- a completed package is not returned by a normal scan.

## Execution rules

The watcher executes only the release envelope returned for the approved package:

- search the exact Output folder and exact Doc title before creation;
- create only accepted documents from the manifest;
- record every created Doc's ID, URL, title, folder, and content hash;
- send the one package Teams message only after all Doc receipts exist;
- record the Teams message ID;
- preserve the manifest hash on every receipt.

If a Doc was created but its receipt failed, reconcile by exact title before retrying. If a Teams message was sent but its receipt failed, inspect the destination chat and record the real message ID instead of resending.

## Stop conditions

Stop and delete the watcher schedule when every working group is complete or `no_action`. Also stop when the operator deliberately ends the review cycle or starts over after reconciling created Docs.

Do not stop the watcher merely because one run found no work. It is resident for the cycle and waits for the next scheduled check.

## Connector use

The watcher uses the same connectors as the parent skill:

- Google Workspace Drive to search the Output folder, create a native Doc, and verify the created item;
- Microsoft 365 Teams to send the approved package message to Mila's verified 1:1 chat.

Connector prompts may still appear per external write. They execute the already-approved manifest and are not another package approval.
