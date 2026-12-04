# Install: CFP Working Group Review

For Mila's Harness. Nothing in this guide requires a terminal.

## 1. Install the skill

Use the Harness skill installer with this repository and path:

- repo: `z6johnson/harness`
- path: `skills/cfp-working-group-review`

The installer names the skill from the folder, so it lands as **CFP Working Group Review**. It refuses to overwrite an existing folder of the same name; remove or rename the old one first if this is an update.

The skill is self-contained. Its Drive folder IDs, both Teams chat IDs, the scoring rubric, the model registry, the review runtime, the watcher bookkeeping, and the Doc renderer all ship inside the folder.

## 2. Connect the connectors and confirm capabilities

| Requirement | Access | Why |
|---|---|---|
| Google Workspace | Drive read and write | Read the Input CSVs and create Docs in Output. |
| Microsoft 365 | Teams chat read and write | Send the new-CSV notice to Mila, the review-complete notice to Zach, the package notice, and the watcher wake. |
| Model catalog | `reasoning-high` and `flash` model types | Score with the required high-reasoning type and format titles with the required flash type. |
| Harness scheduled tasks | Create a recurring task bound to a thread | Keep the resident package watcher checking for page-approved packages. |

No n8n connection, workflow, credential, or webhook is used. No settings file is needed, and the skill never asks for a folder ID or a chat ID.

The model types are resolved against the live catalog. The concrete bindings live only in the bundled model registry; [references/models.md](references/models.md) lists the required defaults and ordered scoring equivalents. If the flash type is unavailable, the run stops as **Blocked** rather than silently formatting with a different model.

## 3. Run the environment check

Invoke the skill once:

```text
$cfp-working-group-review Review this week
```

The first action checks the Harness environment before any external write and reports one of three results:

- **Ready:** the connectors, model types, scheduled-task capability, and local runtime are in place.
- **Blocked:** a required connector, model type, or local capability is missing. Nothing is sent or created until it is fixed.
- **Warning:** the workflow can continue, but the warning names the limitation.

## Optional: share one review between two devices

Two reviewers can work the same batch from separate machines. Create one **private** git repository for review state, for example `cfp-review-state`, and add each reviewer as a collaborator. Do not use the public skill repository for state; it contains proposals and work emails.

On the first device, say **Share review** and give the private repository URL. On the second device, install the same skill version, then say **Share review** with the same URL and choose review-only mode. The first device publishes the manifest and owns the package watcher; the second adopts the same batch and serves the same token path on its own loopback. Either reviewer can record decisions and approve the package. Decisions and package approvals sync through per-submission files, and a genuine disagreement blocks document generation until it is resolved.

Each device still serves its own local page. Send each reviewer the link for their own machine. [references/shared-review.md](references/shared-review.md) has the full setup and conflict rules.

## 4. Let the review cycle start the watcher

The normal **Review this week** action creates one resident watcher thread for the cycle on the package-owning device, with Google and Teams connector access, and a recurring scheduled task every 60 seconds. A review-only device never creates a watcher, even if asked to. It registers the thread and schedule in private local state. A Generate click or package approval wakes the watcher; the schedule is the fallback.

If the watcher stops or the thread is lost, say:

```text
$cfp-working-group-review Watch
```

The action starts or repairs the watcher and processes any approved package immediately. [references/watcher.md](references/watcher.md) has the exact watcher prompt, claim rules, and stop conditions.

## 5. Generate documents from the review page

There is no calendar-day package trigger. When every submission in a WG is decided, the bottom of that WG's review page offers **Generate submission documents**. That stages the accepted submissions, the exact manifest, and one review-complete Teams notice to Zach. The reviewer confirms with **Create N documents**, which records the one package approval and wakes the watcher. If nothing was accepted, the control reads **Complete with no documents**, sends Zach the same review-complete notice, and needs no package approval.

## 6. Know where things live

| Thing | Location |
|---|---|
| Source CSVs | the five `Input/WGx. ...` folders in the shared Drive |
| Approved Docs | the matching `Output/WGx. ...` folders |
| Private working state | local to the reviewer's machine, never in Drive |

The review page is served from the reviewer's own Harness and reached through a random token in the Teams link. The default address is `http://review.localhost:8765`, so the page opens on the same machine that runs the review.

## 7. If something looks wrong

Ask the skill for **Status** to see the phase, model plan, package state, watcher state, and any blocker for each working group. Use **Fix** to reconcile an interrupted send or Doc creation without creating duplicates. Use **Finish** to run the watcher once for approved packages, and **Watch** to repair a stopped watcher. [README.md](README.md) has the full operator walkthrough and troubleshooting list.
