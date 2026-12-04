# Approval And Release Contract

## One package approval, two automatic notices

The workflow has one business approval in a weekly cycle: the package release that creates accepted Google Docs and sends the package notice for a WG. It covers the complete package manifest, not an individual submission, Doc, or connector call.

Two notices are policy-authorized and do not ask for a separate business approval:

1. The new-CSV Teams notice to the reviewer, sent once by the device that prepared the batch.
2. The review-complete Teams notice to the operator, queued when the reviewer clicks **Generate submission documents** and sent once by the package-owning device.

The package approval is recorded by the review page from the reviewer's **Create N documents** click. The page is the approval surface for the package; chat does not ask for a second package approval.

The review-stage manifest and its actions are still recorded for audit. The skill writes an automatic review approval bound to that manifest when it creates a new-CSV notice, so the notice can be sent without a chat approval round trip.

The manifests use the built-in workspace map: the correct named Input or Output folder for the WG and Mila's verified Teams 1:1 chat. Folder and chat setup are not part of the approval request.

## What each approval covers

The review-stage manifest contains the WG, review URL, page hash, Teams chat ID, exact new-CSV message, and the review-send action.

The operator notice contains the WG, reviewer, reviewed and accepted counts, Output folder, Teams chat ID, and exact message. It is informational and authorizes no Doc creation.

The package manifest contains the WG, batch fingerprint, model plan, Output folder, accepted Doc titles and content hashes, Teams chat ID, exact package message, and every package action. The `manifest_hash` is a SHA-256 over the canonical manifest content.

The page generation request records both the `manifest_hash` and a `decisions_hash` over the reviewer's complete decision set. The page approval is accepted only when:

- every submission is reviewed;
- the request belongs to the current batch;
- the decisions still match the recorded `decisions_hash`;
- the approved hash matches the current manifest.

Changing a decision, title, content, folder, chat, message, or model plan changes the hash and invalidates an earlier approval.

An all-rejected WG produces a no-action result with no documents and no package Teams message. It still queues one review-complete notice to the operator, then completes without a package approval.

## Page generation and approval

The reviewer finishes at the bottom of the review page:

1. **Generate submission documents** stages the accepted submissions, writes the exact manifest, and records a generation request. It is unavailable until every submission has a decision. It also queues the review-complete notice to the operator.
2. The page shows the accepted count, destination Output folder, and manifest hash.
3. **Create N documents** records the package approval with `approved_by: Reviewer (review page)` and then attempts an immediate best-effort watcher wake.
4. Decisions lock at generation. **Cancel** before approval clears the request, manifest, staged content, and watch state, and unlocks the decisions.
5. If no submission was accepted, **Complete with no documents** records `no_action`, creates nothing, and requires no approval.

The reviewer never types a manifest hash and never handles a local file.

## Enforcement

The workflow refuses a stale, missing, wrong-stage, or mismatched approval. It refuses to stage a package while any submission in the WG is unreviewed. It refuses to create a Doc for a submission that is not accepted in the approved manifest. Once generation starts, review decisions for that batch are locked.

These checks are part of the skill, not merely instructions to the agent. An approval is an authorization record tied to the exact manifest hash and decision set.

## External actions

Before package work, the resident watcher sends any pending review-complete notice to the operator and records its message ID. After approval, it executes only the actions in the authorized release envelope:

- Google Drive: search the approved Output folder by exact title, then create a native Google Doc from the approved HTML title and content.
- Teams: send the approved package message text to the approved chat.

Search before creation. If the exact Doc already exists, record it rather than making a duplicate. Record every Doc immediately. Do not send the package notice until all expected Doc receipts exist.

The watcher claims one package at a time with a 15-minute claim lease. A live claim owned by another watcher blocks the package; an expired claim may be resumed.

## Connector prompts

Harness connector writes can require a platform-level confirmation for each call. The skill cannot remove those prompts. They are execution confirmations for an already-approved manifest, not additional business approvals. State this distinction plainly and do not promise a single platform click.

## Idempotency and failure handling

- Repeating a completed release returns `already_released` and emits no new actions.
- Local staged content is deterministic for unchanged inputs.
- If one Doc fails, stop before the Teams notice. Fix the failure, search for any partial result, record it if real, and resume.
- If a Teams send returns an ID but recording fails, inspect the chat history and record the real ID; do not resend.
- If an unapproved generation request is stale, cancel it from the review page before changing a decision.
- Drive cleanup is optional. Without Drive organize support, do not claim an erroneous Doc can be trashed. Rehearse against a test folder.
