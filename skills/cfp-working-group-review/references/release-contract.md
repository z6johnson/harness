# Approval And Release Contract

## One business approval per external stage

The workflow has two external stages in a weekly cycle:

1. The review notice that sends the review link for a WG.
2. The package release that creates accepted Google Docs and sends the package notice for a WG.

Each stage gets exactly one business approval per WG. That approval covers the complete stage manifest, not an individual submission, Doc, or connector call.

The manifests use the built-in workspace map: the correct named Input or Output folder for the WG and Mila's verified Teams 1:1 chat. Folder and chat setup are not part of the approval request.

## What each approval covers

The review-stage manifest contains the WG, review URL, page hash, Teams chat ID, exact message, and the review-send action.

The package manifest contains the WG, batch fingerprint, Output folder, accepted Doc titles and content hashes, Teams chat ID, exact package message, and every package action. The `manifest_hash` is a SHA-256 over the canonical manifest content. Changing a decision, title, content, folder, chat, or message changes the hash and invalidates an earlier approval.

An all-rejected WG produces a no-action result with no documents, no Teams message, and no actions. It completes without a package approval.

## Required user confirmation

Show the operator the stage summary returned by **Review this week** or **Continue**, including:

- the exact `manifest_hash`;
- the count and names of accepted submissions for a package;
- the destination folder name and ID;
- the destination chat;
- the exact Teams message;
- the action count.

Ask once, for example: `Release this exact WG1 package manifest d49217...?` Record approval only after an explicit yes. A general `go ahead` from before the manifest was prepared is not approval of that manifest. A changed manifest requires a new question.

## Enforcement

The workflow refuses a stale, missing, or wrong-stage approval. It refuses to stage a package while any submission in the WG is unreviewed. It refuses to create a Doc for a submission that is not accepted in the approved manifest. Once a package approval is recorded, review decisions for that batch are locked.

These checks are part of the skill, not merely instructions to the agent. An approval is an authorization record tied to the exact manifest hash.

## External actions

After approval, execute only the actions in the authorized manifest:

- Google Drive: create a native Google Doc from the approved HTML title and content in the approved Output folder.
- Teams: send the approved message text to the approved chat.

Search the Output folder by exact title before creation. If the exact Doc already exists, record it rather than making a duplicate. Record every Doc immediately. Do not send the package notice until all expected Doc receipts exist.

## Connector prompts

Harness connector writes can require a platform-level confirmation for each call. The skill cannot remove those prompts. They are execution confirmations for an already-approved manifest, not additional business approvals. State this distinction plainly and do not promise a single platform click.

## Idempotency and failure handling

- Repeating a completed release returns `already_released` and emits no new actions.
- Local staged content is deterministic for unchanged inputs.
- If one Doc fails, stop before the Teams notice. Fix the failure, search for any partial result, record it if real, and resume.
- If a Teams send returns an ID but recording fails, inspect the chat history and record the real ID; do not resend.
- Drive cleanup is optional. Without Drive organize support, do not claim an erroneous Doc can be trashed. Rehearse against a test folder.
