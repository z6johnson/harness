# Harness Setup And Environment Check

## Operator setup

The normal installation needs no local configuration. The skill contains the workspace map, the review runtime, and the scoring workflow. Confirm only these four things:

| Setting | Required value | Why |
|---|---|---|
| Skill | CFP Working Group Review is installed | Provides the Harness actions and bundled runtime. |
| Google Workspace | Drive read and write | Read the Input folders and create one Doc per accepted submission. |
| Microsoft 365 | Teams chat read and write | Verify the destination and send the review and package notices. |
| Review browser | Can open a tokenized local review page | Lets the reviewer work without files, spreadsheets, or exports. |

Optional: enable Drive organize and trash only if automated cleanup is required. The core workflow never deletes or moves a Doc.

No n8n connection, workflow ID, credential, or webhook is required.

Drive reads are connector reads. CSV listing uses `googleworkspace_drive_search` on the built-in Input folder ID, and CSV content uses `googleworkspace_drive_content_get` on the exact item ID. Opening Drive in a browser, scraping the Drive page, or asking the operator to download and re-upload an Input CSV is never the supported path. If the connector cannot read the file, report **Blocked**.

## Built-in Drive workspace

The shared root is `1HAfbAmvKTD2mxyOKo9HBbOIGKApUmeFy`.

| Parent | ID |
|---|---|
| Input | `1nlV_QnSr_l4_ao2G0Q3WbBK8XKcFRqOT` |
| Output | `1Ax9V_clwFUkIvRxnnRZlVfAu5o0ZGxBe` |

| WG | Folder name | Input ID | Output ID |
|---|---|---|---|
| WG1 | `WG1. AI and Health` | `1i2lLFHejo0S-xiEU5xXIMlSgIpzI9AOK` | `1_m2EYMNKaX8aoZHkpzI30LCsGwZhOfFC` |
| WG2 | `WG2. AI for Learning & Work` | `1f9x4dtHgz2PaZB7dbriFLRUOWAxz9ZRP` | `1QT0Ps7r0v-RwP0y8upudRGOdKH5OJSbn` |
| WG3 | `WG3. AI to Protect Humans & Humanity` | `11iREEDe-MgbWTbtybPRegHWyqR2zpsuy` | `1xRTv3YMf3wrUX7zSq52NRCGAag6k1bpH` |
| WG4 | `WG4. AI for Discovery & Innovation` | `1a6zsTrMkXq09NlWzbj6F55Vma7e470JN` | `1G6YruP-E3tq7pDieCt1svNcY4EwAzrZB` |
| WG5 | `WG5. AI and the Public Good` | `149sg5UTX3hnTMX4Y-KhdKuFslYIK6Bxl` | `1mTBslHOsBOPN20Acw2N6NgkZ613n0b4R` |

The IDs are embedded in the skill. Do not ask the operator to copy folder URLs, create a settings file, or enter a Drive ID.

## Built-in Teams destinations

| Person | Chat ID | Use |
|---|---|---|
| Mila | `19:a7d25a4c-30ac-4a2d-b8db-10c7fafea7ca_abcc9400-2384-4b04-94f3-a369ec790684@unq.gbl.spaces` | Default review-link and package recipient. |
| Zach | `48:notes` | Operator test notice from Zach's own Harness. |

`48:notes` means the caller's own self-chat. It is Zach's self-chat only when the skill runs in Zach's Harness. Mila receives review and package notices through her explicit 1:1 chat ID above, never through `48:notes`.

## Environment check behavior

The first **Review this week** action checks the environment before any external write. It reports one of three results in the Harness conversation:

- **Ready:** the skill can read the Input folders and has the connectors needed for the current stage.
- **Blocked:** a required connector or local capability is missing. Nothing external is written until it is fixed.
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
