# Shared Review Across Devices

Two reviewers can work the same batch from different devices through a private git repository. The public skill repository stays code-only. Review state contains proposals, work emails, notes, and approvals, so it belongs in a private state remote.

## What Syncs

For each prepared batch:

- the immutable batch record and scores;
- the review manifest and its hash;
- one decision file per submission;
- the new-CSV notice, review-complete notice, and their message receipts;
- the package request, approval, receipts, and staged Doc HTML.

Each batch lives under `state/<wg>/<batch_fingerprint>/`. The manifest hash and batch fingerprint are the identity of the shared review.

## Setup

1. Create a private repository, for example `cfp-review-state`. Do not make it public.
2. In the skill, run **Share review**. It records the remote, clones it to the private sync checkout, and publishes the current batch.
3. On the second device, install the same skill version, pull the private repository once, and run **Share review** with the same remote and that reviewer's name. Choose review-only mode on this device during setup.
4. Add each reviewer as a collaborator on the private repository. Never add a public link.

The checkout is separate from the working state at `~/.cfp-working-group-review`. It is a regular git clone, so each device uses its normal GitHub credentials. The skill never stores a token itself.

## Consistency Rules

- The first device that prepares a batch publishes it. The other device pulls and adopts that exact batch instead of preparing a second one.
- The second device does not need the original CSV. Adoption reads the published batch, scores, and manifest from the private state repo, so a CSV that is too large for a single connector result never blocks the second reviewer.
- A device refuses to serve or publish when its batch fingerprint differs from the shared batch while that local batch still has open review or package work.
- When the local batch is already complete or `no_action`, adopting a different shared batch archives the finished copy under `history/` automatically. No manual state surgery is needed to switch batches.
- Status reports the adopted batch as `batch_origin: shared` and includes the review URL and review manifest hash for every working group, including adopted ones.
- The review manifest is verified against its SHA-256 before adoption or import.
- Decisions merge per submission. The newest `reviewed_at` wins, and the previous value stays in the conflict record when both reviewers decided the same submission within ten minutes.
- A conflict blocks document generation on every device until a reviewer records a decision for that submission again.
- Package approvals are single-hash. Two different approved hashes are a hard error, never a silent overwrite.
- Exactly one device owns the package watcher. A review-only device records the same approval but never claims it, creates Docs, or sends the package notice.
- Doc receipts merge by submission ID. A completed receipt is never recreated.

## Review Links

Each device serves its own local review page. The shared batch keeps the same token, so the path is identical, but the host is local to each machine. Give each reviewer the link for their own device. Do not send one reviewer a `review.localhost` URL that points at the other machine.

If both reviewers should open one URL, put the review server on one always-on machine and share that machine's address through an approved private network path. Do not use a public tunnel for proposal data.

## Review-Only Devices

Every device can run its own review page, but only one device should generate documents. On the non-owning device, **Share review** records `sync.watcher: false`, and Status reports `review-only`.

A review-only device still:

- serves the current shared batch and the same review token path on its own loopback;
- records decisions, conflicts, and package approvals;
- publishes those changes so the owning device sees them.

It does not register a watcher thread, claim a package, create Docs, or send the package notice. The approval itself is shared, so a reviewer can approve from either page and the owning watcher executes it.

To change roles deliberately, run **Share review** again on the device that should own the watcher. Never run two watchers on one batch.

## Failure Handling

- When the remote is unreachable, the local page keeps working and shows the last sync error in Status.
- When a push races another device, the skill rebases, re-merges decisions, and retries up to three times.
- When git reports a real conflict, the skill stops instead of guessing. Resolve it in the private state checkout.
- Removing the private state repository or making it public is a data exposure event. Rotate access and treat the proposals as disclosed.
