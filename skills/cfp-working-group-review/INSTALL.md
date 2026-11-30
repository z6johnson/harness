# Install: CFP Working Group Review

For Mila's Harness. Nothing in this guide requires a terminal.

## 1. Install the skill

Use the Harness skill installer with this repository and path:

- repo: `z6johnson/harness`
- path: `skills/cfp-working-group-review`

The installer names the skill from the folder, so it lands as **CFP Working Group Review**. It refuses to overwrite an existing folder of the same name; remove or rename the old one first if this is an update.

The skill is self-contained. Its Drive folder IDs, both Teams chat IDs, the scoring rubric, the review runtime, and the Doc renderer all ship inside the folder.

## 2. Connect two things

| Connector | Access | Why |
|---|---|---|
| Google Workspace | Drive read and write | Read the Input CSVs and create Docs in Output. |
| Microsoft 365 | Teams chat read and write | Send the review link and the package notice. |

No n8n connection, workflow, credential, or webhook is used. No settings file is needed, and the skill never asks for a folder ID or a chat ID.

## 3. Run the environment check

Invoke the skill once:

```text
$cfp-working-group-review Review this week
```

The first action checks the Harness environment before any external write and reports one of three results:

- **Ready:** the connectors and local runtime are in place.
- **Blocked:** a required connector or local capability is missing. Nothing is sent or created until it is fixed.
- **Warning:** the workflow can continue, but the warning names the limitation.

## 4. Know where things live

| Thing | Location |
|---|---|
| Source CSVs | the five `Input/WGx. ...` folders in the shared Drive |
| Approved Docs | the matching `Output/WGx. ...` folders |
| Private working state | local to the reviewer's machine, never in Drive |

The review page is served from the reviewer's own Harness and reached through a random token in the Teams link. The default address is `http://review.localhost:8765`, so the page opens on the same machine that runs the review.

## 5. If something looks wrong

Ask the skill for **Status** to see the phase and any blocker for each working group, or **Fix** to reconcile an interrupted send or Doc creation without creating duplicates. [README.md](README.md) has the full operator walkthrough and troubleshooting list.
