# Senate Chair Skill

This folder packages the **Senate Chair** local operations skill for
TritonAI Harness: guided setup, Senate Chair Outlook linking, shared Google
Drive linking, mail/Drive/folder/pasted intake, case management, a local
Kanban board, and a daily briefing.

## Designed for non-technical users

The Chair never installs dependencies, writes Python, or runs CLI commands.
Everything is driven by natural-language prompts. No command name or `$`
syntax is needed:

```text
Update my Senate Chair skill, initialize my data root, and process new materials.
```

On first use the assistant runs `bin/senate-chair doctor`, which verifies the
runtime and links. If Python is missing, the assistant installs it
automatically (`uv python install 3.12` or `brew install python@3.12`); all
skill functionality is packaged behind the single `senate-chair` command.

## Setup experience

Setup asks three questions and verifies the links:

1. **Email account** — recommend the **Senate Chair Outlook account**. Also
   offer the personal university Outlook account, Gmail, or intake-folder-only.
   The assistant shows the connected account address and asks for one
   confirmation before linking.
2. **Document repository** — the Chair names the shared Google Drive (or
   pastes a link); the assistant searches Drive, shows matches, and links the
   confirmed folder.
3. **Data root** — defaults to `~/SenateChair`.

The skill stores only labels, display addresses, and the Drive folder
name/ID — never credentials or OAuth tokens.

## Local actions

- **Update and process:** `Update my Senate Chair skill, initialize my data root, and process new materials.`
- **Process:** `Process my new Senate Chair materials.`
- **Board:** `Show me my Senate Chair board.`
- **Briefing:** `Run my Senate Chair daily briefing.`
- **Link Drive:** `Link the shared Google Drive for Senate Chair.`
- **Switch account:** `Switch my linked email account to the Senate Chair account.`
- **Status:** `Show my Senate Chair setup status.`

The assistant-side command surface is documented in
`references/harness-actions.md` and `references/case-format.md`.

## Assistant commands

All functionality is packaged as one command, run through `bin/senate-chair`
(or `senate-chair` after `install-command`): `doctor`, `setup`, `new-item`,
`process` (legacy JSON), `link-drive`, `link-account`, `triage`, `board`,
`brief`, `list`, `mark`, `serve`, `status`, and `install-command`. Item
intake uses the single-command `new-item` flow — no JSON files or copy/paste.

## Distribution

Install by link from this repository, using the Harness **Add From Link**
flow with the hosted bundle:

```text
https://raw.githubusercontent.com/z6johnson/harness/main/bundle/senate-chair.bundle.json
```

The bundle is generated from this folder; regenerate it after editing the
skill with `python3 tools/build_bundle.py` at the repository root.

Build the handoff zip from the parent directory so the archive unpacks as a
single `senate-chair/` folder:

```bash
zip -rX senate-chair-$(date +%Y-%m-%d).zip senate-chair \
  -x "*.DS_Store" "*/__pycache__/*" "*.pyc"
```

The Chair unzips it into the Harness skills directory
(`~/.tritonai-harness/codex/skills/` for a default TritonAI install) and
starts a new turn. `INSTALL.md` is the one-page handoff for the Chair; the
repository folder path also works through the Harness skill installer.
