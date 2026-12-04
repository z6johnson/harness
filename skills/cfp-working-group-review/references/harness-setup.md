# Harness Setup And Environment Check

## Operator setup

The normal installation needs no local configuration. The skill contains the workspace map, the model registry, the review runtime, the watcher bookkeeping, and the scoring workflow. Confirm only these things:

| Setting | Required value | Why |
|---|---|---|
| Skill | CFP Working Group Review is installed | Provides the Harness actions and bundled runtime. |
| Google Workspace | Drive read and write | Read the Input folders and create one Doc per accepted submission. |
| Microsoft 365 | Teams chat read and write | Verify the destination and send the review and package notices. |
| Model catalog | `reasoning-high` and `flash` model types | Score with the required high-reasoning type and format titles with the required flash type. |
| Harness scheduled tasks | Create a recurring task bound to a thread | Keep the resident package watcher checking for page-approved packages. |
| Review browser | Can open a tokenized local review page | Lets the reviewer work without files, spreadsheets, or exports. |

Optional: enable Drive organize and trash only if automated cleanup is required. The core workflow never deletes or moves a Doc.

No n8n connection, workflow ID, credential, or webhook is required.

## Model types

The skill never hard-codes a model choice in a prompt. It resolves two model type variables against the live catalog before scoring:

| Role | Model type |
|---|---|
| scoring | `reasoning-high` |
| formatting | `flash` |

The concrete default and ordered scoring equivalents live only in the model registry and [models.md](models.md). A scoring equivalent is used only when the required default is absent. The flash type has no equivalent; if it is absent, report **Blocked** before scoring or formatting.

Record the resolved plan and plan hash in the private scoring record. The batch, Status, package manifest, and approved Doc all carry the same plan. Do not score in the main conversation model and do not let a child task choose another model.

## Resident watcher

The package watcher is a dedicated Harness agent thread with Google and Teams connector access plus a recurring scheduled task every 60 seconds. It is not a shell service. The normal **Review this week** action creates and registers it; **Watch** starts or repairs it.

The watcher executes only a package approved by the review page. It never creates a Doc without that approval, never sends the package notice before every Doc receipt exists, and never creates a second Doc for a submission that already has a receipt. [watcher.md](watcher.md) has the exact thread prompt and recovery rules.

If the environment cannot create or message a thread, or cannot create a recurring scheduled task, report **Blocked** for the watcher. The review page can still collect decisions, but package delivery will wait until the watcher capability is available.

Drive reads are connector reads. CSV listing uses `googleworkspace_drive_search` on the built-in Input folder ID, and CSV content uses `googleworkspace_drive_content_get` on the exact item ID. Opening Drive in a browser, scraping the Drive page, or asking the operator to download and re-upload an Input CSV is never the supported path. If the connector cannot read the file, report **Blocked**.

## Built-in Drive workspace

| WG | Input folder | Output folder |
|---|---|---|
| WG1 | `Input/WG1. AI and Health` | `Output/WG1. AI and Health` |
| WG2 | `Input/WG2. AI for Learning & Work` | `Output/WG2. AI for Learning & Work` |
| WG3 | `Input/WG3. AI to Protect Humans & Humanity` | `Output/WG3. AI to Protect Humans & Humanity` |
| WG4 | `Input/WG4. AI for Discovery & Innovation` | `Output/WG4. AI for Discovery & Innovation` |
| WG5 | `Input/WG5. AI and the Public Good` | `Output/WG5. AI and the Public Good` |

The folder IDs are embedded in the runtime. Do not ask the operator to copy folder URLs, create a settings file, or enter a Drive ID.

## Built-in Teams destinations

| Person | Destination | Use |
|---|---|---|
| Mila | Her 1:1 chat, built in | Default review-link and package recipient. |
| Zach | `48:notes` | Operator test notice from Zach's own Harness. |

`48:notes` means the caller's own self-chat. It is Zach's self-chat only when the skill runs in Zach's Harness. Mila receives review and package notices through her built-in 1:1 destination, never through `48:notes`.

## Environment check behavior

The first **Review this week** action checks the environment before any external write. It resolves the model types and checks the watcher prerequisites. It reports one of three results in the Harness conversation:

- **Ready:** the skill can read the Input folders and has the connectors needed for the current stage.
- **Blocked:** a required connector, model type, scheduled-task capability, or local capability is missing. Nothing external is written until it is fixed.
- **Warning:** the workflow can continue, but a limitation applies. The warning names the consequence.

The operator does not run a separate setup or environment step. **Status** repeats the diagnostic summary, and **Fix** checks an interrupted stage without creating duplicates.

The local check does not prove that Drive permissions still allow writes, that the chat ID still resolves for a different account, or that a review URL is reachable from another device. When the environment changes, verify those with read-only Google and Teams reads before approving an external stage.

## Review URL reachability

The review browser serves HTTP and binds to the Harness review host. For a reviewer using the same computer, a dotted host such as `http://review.localhost:8765` is the default. A bare `localhost` or an IP address is not reliably clickable in Teams.

For another device on the same network, the review host must be reachable from that device. For a public or remote reviewer, use a deliberate TLS reverse proxy and an HTTPS origin. Changing the review URL invalidates the review manifest, so Harness must prepare the page and ask for a new review-stage approval.

## Expected warnings

- **Drive organize or trash unavailable:** acceptable unless automated cleanup is required. Search and reconcile instead of deleting.
- **Review browser already running:** expected when the page is open. Do not start a second review surface.
- **HTTPS review URL with a local HTTP server:** use a TLS reverse proxy or a dotted HTTP host.
- **Connector confirmation prompts:** Harness may ask per external write. The skill cannot disable those prompts.

## Data protection

The private local state contains submitter names, emails, proposal text, and review notes. Keep it on the user's own machine, use private permissions, and do not sync it into a shared folder.

The review page is protected by a random token but is still local HTTP. Do not expose the review port publicly without a deliberate access-control decision.
