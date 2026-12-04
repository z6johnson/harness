# Model Consistency Contract

Every user of this skill scores and formats with the same model types. The workflow never chooses a model ad hoc, never inherits the main conversation model for scoring, and never lets a child task choose a different model.

## Roles and model type variables

The skill refers to roles and model types, not literal model names. Concrete provider/model bindings live only in the bundled model registry and in the table below.

| Role | Model type variable | Purpose |
|---|---|---|
| `scoring` | `reasoning-high` | Read each proposal, apply the five-criterion rubric, and write scores, rationales, fit summary, and flags. |
| `formatting` | `flash` | Produce the short session title and one-line subtitle used on the review page and in the package Doc. |

## Registered bindings

The first binding for each type is required. A scoring equivalent is used only when the preferred binding is absent from the live capability catalog, in the fixed order shown. Formatting has no equivalent; if the flash binding is unavailable, the workflow stops as **Blocked**.

| Model type | Order | Provider instance | Model | Required options |
|---|---|---|---|---|
| `reasoning-high` | required default | `codex` | `api-glm-5.3` | `reasoningEffort: high` |
| `reasoning-high` | equivalent 1 | `codex_frontier` | `gpt-6.1-sol` | `reasoningEffort: high` |
| `reasoning-high` | equivalent 2 | `claudeAgent` | `claude-opus-5-5` | `effort: high` |
| `flash` | required default | `codex` | `api-glm-5.3-flash` | `reasoningEffort: high` |

The preferred scoring binding is the GLM 5.3 high-effort model. The two registered equivalents preserve the high-reasoning requirement when that binding is unavailable. The resolved plan records which binding was actually used.

## Resolution and validation

Before scoring, resolve both model types against the live Harness capability catalog. The plan records:

- the schema version;
- the role-to-model-type mapping;
- the exact provider instance, model, and options for each role;
- whether a scoring equivalent was used;
- the rubric version and both prompt versions;
- a SHA-256 plan hash over the canonical plan.

Record the plan in the private scoring record before any scoring. The runtime rejects a scoring record when:

- the plan is missing;
- the rubric or prompt version does not match the installed skill;
- a role uses a model type other than the registry's type;
- a role uses an unregistered provider/model/options combination;
- the plan hash does not match its contents;
- the plan differs from the plan recorded on the prepared batch.

Never edit a recorded plan to make a batch pass. A changed plan requires a deliberate new batch.

## Delegation rules

The parent agent prepares the rubric, delegates, validates, and merges. It does not score in the main conversation model.

1. Resolve the plan and record it before scoring.
2. Create one scoring child task whose target is exactly the resolved `scoring` binding.
3. Create one formatting child task whose target is exactly the resolved `formatting` binding.
4. Give each child only its role, rubric/prompt, and the needed submission content. Do not let it inherit the parent model or select another model.
5. Validate the returned records against the same plan. Merge only validated output.

The plan hash travels into the batch fingerprint, the package manifest, Status, and the approved package Doc. Every user can see which model types and concrete bindings produced the result.

## No shared score cache

The skill does not keep a shared score-only cache keyed by CSV hash plus plan hash. Each weekly batch keeps its own private scoring record and plan metadata. This avoids reusing scores across users or environments where the prose prompt, rubric, or resolved binding could differ even when the two hashes match.
