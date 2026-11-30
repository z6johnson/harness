# Harness Actions

These prompts are the entire user-facing surface. The Chair never runs CLI
commands; the assistant executes the packaged `senate-chair` commands
behind these prompts. The default skill chip uses the first prompt, and every
prompt here is plain language: the Chair never types a command name, tool
name, or `$` syntax.

All assistant-side commands go through the wrapper at `bin/senate-chair`
(or `senate-chair` after `install-command`), never through raw Python
invocations.

## Update, initialize, and process

```text
Update my Senate Chair skill, initialize my data root, and process new materials.
```

1. Verify the model policy first.
2. If the Chair asked for an update, or handed over a newer `senate-chair`
   folder or zip, replace only the skill folder in the harness skills
   directory. Never move, rewrite, or re-initialize the data root during an
   update, and never delete `~/.senate-chair/root`.
3. Run the deployment check:

```bash
bin/senate-chair doctor
```

   If it reports that Python is missing, install it automatically (`uv
   python install 3.12`, or `brew install python@3.12` on macOS), then
   re-run `doctor`. The Chair should never be asked to install anything.
   If it reports a data root that does not exist, check
   `~/.senate-chair/root` first: a stale pointer is the common cause. Point
   it back at the Chair's real root instead of creating a second one.

4. If the data root is uninitialized, ask only:
   - the email account: `Senate Chair Outlook account (recommended)`,
     `Personal university Outlook account`, `Gmail`, or `Intake folder and
     pasted text only`
   - the shared Google Drive repository: search Drive for the Chair's
     answer, show matches, and let the Chair confirm one
   - the data root, defaulting to `~/SenateChair`
5. Verify the connected Outlook account matches the Chair's choice per
   `references/account-access.md`.
6. Run one command with the confirmed choices:

```bash
bin/senate-chair setup --root <root> --account <outlook-chair|outlook-personal|gmail|none> \
  [--account-address <address>] [--drive-name <name>] [--drive-id <id>]
```

7. Optionally install the short command for later turns:

```bash
bin/senate-chair install-command
```

8. Continue directly into the normal intake workflow.

## Process

```text
Process my new Senate Chair materials.
```

Collect new mail from the linked account, new documents from the linked
Drive repository, new files in `<root>/intake/`, and pasted text. For each
item, run one command (no JSON files, no copy/paste):

```bash
bin/senate-chair new-item --source-type <email|file|pasted> [--ref <reference>] \
  --summary "<120 words or fewer>" --topic "<taxonomy label>" --priority <priority> \
  [--deadline "YYYY-MM-DD|verbatim source sentence"] \
  --case-action <new|existing> [--case-id <id> | --case-title "<title>"] \
  --confidence <high|medium|low> --reason "<why>" \
  [--suggested-owner <owner>] [--suggested-next-action <action>] [--confidential]
```

After the mail batch, record it with `mark --mail-run YYYY-MM-DD`; after the
Drive batch, record it with `mark --drive-run YYYY-MM-DD`.

## View board

```text
Show me my Senate Chair board.
```

```bash
bin/senate-chair board
```

Then open `<root>/board/index.html` locally. In TritonAI Harness, use the
collaborative preview browser when available; on macOS, `open <root>/board/index.html`
also works. For drag-and-drop editing, use `serve` and keep the server bound
to `127.0.0.1`.

## Daily briefing

```text
Run my Senate Chair daily briefing.
```

```bash
bin/senate-chair brief
```

Synthesize the returned JSON into 200 words or fewer, include two or three
suggested first actions, save it to `<root>/briefings/YYYY-MM-DD.md`, and
show it.

## Link the document repository

```text
Link the shared Google Drive for Senate Chair.
```

Search Drive for the Chair's named folder, confirm the match, then:

```bash
bin/senate-chair link-drive --name "<folder name>" --drive-id "<folder id>"
```

## Switch linked account

```text
Switch my linked email account to the Senate Chair account.
```

Use this whenever the wrong account was selected during setup or the Chair
wants a different account scope. Also accept close variants such as "change"
or "update my linked email account."

1. Check which Outlook account the Harness integration is connected to and
   show the Chair its address.
2. If it is the Senate Chair account, ask for one confirmation, then:

```bash
bin/senate-chair link-account --account outlook-chair --account-address "<address>"
```

3. If it is still the personal university account, guide the Chair to
   connect the Senate Chair account in Harness account settings first. Do
   not relabel the root until the Senate Chair account is actually connected
   and confirmed.
4. `none` disables mail and calendar; `outlook-personal` and `gmail` are
   recorded the same way, but personal-university scope is not used for
   Senate business.

## Status and health

```text
Show my Senate Chair setup status.
```

```bash
bin/senate-chair status
bin/senate-chair doctor
```

The remembered root is stored in `~/.senate-chair/root`. That pointer
contains only the local path, never Chair content. Override it for one
command with `--root` or for a session with `SENATE_CHAIR_ROOT`.
