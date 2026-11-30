# Senate Chair Skill: Install Guide

This package gives your Harness the Senate Chair operations workflow: intake
from mail and shared Drive, case tracking, a local Kanban board, a daily
briefing, and reply drafting. You never run commands yourself; you send plain
language prompts and the assistant does the work.

## Before you install

1. **TritonAI Harness** with an approved UCSD on-prem model selected. The
   skill refuses to run on cloud models by design, because it handles Senate
   correspondence, cases, and scheduling.
2. **Microsoft 365 connected** to the Senate Chair Outlook account. Connect it
   in Harness account settings, then confirm the address it shows.
3. **Google Workspace connected** for the shared Drive document repository.

Python 3.9 or newer is used locally. If it is missing, the assistant installs
it for you on first run.

## Install

1. Unzip `senate-chair-*.zip`. You get one folder named `senate-chair`.
2. Move that folder into your Harness skills directory:
   - TritonAI Harness: `~/.tritonai-harness/codex/skills/senate-chair`
   - Some installations use: `~/.codex/skills/senate-chair`
3. Start a new turn in Harness so it picks up the skill.
4. Send: `Update my Senate Chair skill, initialize my data root, and process new materials.`

If you installed from a link instead of a folder, the skill may need its
command made executable once. Say `Fix my Senate Chair skill permissions`
and the assistant will do it.

Do not rename the folder. The skill name and the folder name must both stay
`senate-chair`.

## First run

The assistant checks the deployment, then asks three questions:

1. **Email account:** choose the Senate Chair Outlook account. It shows the
   connected address and asks you to confirm it once.
2. **Shared Google Drive:** name the folder or paste its link. The assistant
   searches Drive and shows matches for you to confirm.
3. **Data root:** press Enter to accept `~/SenateChair`.

It then reads new materials and builds your board. Nothing is sent to anyone:
replies are saved as unsent drafts, and calendar changes wait for your yes.

## Everyday prompts

- `Process my new Senate Chair materials.`
- `Show me my Senate Chair board.`
- `Run my Senate Chair daily briefing.`
- `Show my Senate Chair setup status.`

## Where your data lives

Everything stays under your data root (`~/SenateChair` by default): cases,
summaries, briefings, and the board. The board is served only on
`127.0.0.1`. Setup records only account labels, display addresses, and the
Drive folder name and ID. No credentials or tokens are stored by the skill.

## Updating and removing

- **Update:** replace the `senate-chair` folder with a newer package. Your
  data root is untouched.
- **Remove:** delete the `senate-chair` folder from the skills directory.
  Delete `~/SenateChair` only if you also want to discard your cases.

## If something looks wrong

Send: `Show my Senate Chair setup status.` The assistant runs the
health check and reports which link or file is missing.
