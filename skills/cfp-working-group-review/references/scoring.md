# AI Scoring And Review Validation

## Scope

Score only the submitted CSV content. Do not browse for outside facts, infer protected traits, or reward polished writing by itself. The AI triage is a screening recommendation, not a final selection decision.

## Required model plan

Scoring and formatting follow the model consistency contract in [models.md](models.md). Before any scoring, resolve the `reasoning-high` scoring type and the `flash` formatting type against the live Harness capability catalog and record the exact plan plus plan hash in the private scoring record.

- Score in one delegated child task whose target is exactly the resolved scoring binding. Do not score in the main conversation model and do not let the child inherit or choose a model.
- Produce titles and subtitles in a separate delegated child task whose target is exactly the resolved formatting binding.
- Use a scoring equivalent only when the registered required default is unavailable, in the fixed order in the registry.
- Stop as **Blocked** if the required flash type is unavailable.

The runtime rejects a scoring record with a missing plan, a mismatched rubric or prompt version, an unregistered binding, an invalid plan hash, or a plan that differs from the prepared batch. Never edit a recorded plan to make a batch pass. A changed plan requires a deliberate new batch.

## Five criteria

Score every criterion `0`, `1`, or `2`. The maximum is 10. A total of 5 or more is an AI Accept; 1-4 is an AI Reject. A total of 0 is a clear reject.

| Criterion | 0 | 1 | 2 |
|---|---|---|---|
| Program and theme relevance | Does not connect to the WG or the conference purpose. | Adjacent or broadly relevant, but the connection is thin. | Directly addresses the WG remit and a cross-UC question the program needs. |
| Approach or line of inquiry | No usable method, design, or argument. | A plausible approach with important gaps in design or execution. | Concrete, coherent method or inquiry with the decisions and constraints made visible. |
| Evidence and outcomes | Assertion only; no evidence or outcome. | Early, anecdotal, or uncontrolled evidence, with some limits acknowledged. | Specific results or evidence, correctly bounded, including what did not work. |
| Replicability and transferability | A one-off local story with no reusable component. | Some documentation or lessons that another campus could adapt. | A reusable method, dataset, template, or evaluation that other UC groups can apply. |
| Stakes and responsible use | Risks and affected people are absent. | Generic mention of ethics or risk without operational choices. | Named risks, affected communities, governance, and concrete responsible-use choices. |

Use whole integers only. Do not use half points. Keep each rationale to one or two specific sentences tied to the proposal.

## Mandatory manual-review flags

These flags are independent of the five scores and cannot be removed by the scoring agent. They make an eligibility question visible to the reviewer; they do not change the AI total or recommendation.

Add a manual-review flag when either condition is true:

1. The submitter's **Work Email** is missing, invalid, or is not from a UC domain.
2. **Survey (Optional): Contact Email** is provided and is invalid or not from a UC domain.
3. **Survey (Optional): Role** is Student, Alumni, Alumn, Alumnus, Alumna, Alumnae, or another student/alumni variant.

The eligibility check covers these UC-affiliated domains and their subdomains: `ucsd.edu`, `ucla.edu`, `berkeley.edu`, `ucdavis.edu`, `ucsf.edu`, `uci.edu`, `ucsb.edu`, `ucsc.edu`, `ucr.edu`, `ucmerced.edu`, `ucop.edu`, `ucanr.edu`, `lbl.gov`, `llnl.gov`, and `lanl.gov`.

The runtime adds the required flags automatically. Keep any additional proposal-specific flags, but never remove a `Manual review:` flag. Use a separate flag for each reason, for example:

```text
Manual review: Work email is not from a UC domain (example.com).
Manual review: Contact email is not from a UC domain (gmail.com).
Manual review: Role is student or alumni (Student).
```

### Zero-criterion flags

Any criterion scored `0` also produces a mandatory `Manual review:` flag, for example:

```text
Manual review: Zero on Evidence and outcomes (assertion only, no evidence).
```

A zero is an absence, not a low score, so a submission can total 5 or more on its other four criteria while offering nothing on one. The flag keeps that profile visible to the reviewer. It does not change the total, and it does not change the AI recommendation: a total of 5 or more with a zero still reads as AI Accept with a flag attached. Score the criteria as the text requires and let the runtime add these flags; do not suppress a zero to avoid the flag or raise it to hide a gap.

## Scoring record

The **Review this week** control creates a private scoring record with a `submissions` list when scoring is needed. Complete it through the bundled runtime. Never ask the operator to open, edit, or export a scoring file. Keep the submission IDs and proposal text intact. The record also carries `_meta` with the resolved `model_plan`, its `model_plan_hash`, the rubric version, and both prompt versions. Each scored submission uses this shape:

- `title`: a short session title, no more than 140 characters.
- `subtitle`: one line that explains the session's angle.
- `scores`: exactly five objects in rubric order, each with `criterion`, `score`, and `rationale`.
- `fit`: a short screening summary that explains the score and the strongest reason to include or exclude it.
- `flags`: the mandatory `Manual review:` flags plus material limitations, provisional evidence, conflicts, or verification needs.

Example entry:

```json
{
  "id": "T01",
  "title": "Sepsis alert retraining",
  "subtitle": "Cutting alert fatigue without missing fast deterioration",
  "scores": [
    {"criterion": "Program and theme relevance", "score": 2, "rationale": "Directly addresses alert fatigue in a UC health system."},
    {"criterion": "Approach or line of inquiry", "score": 2, "rationale": "Uses a stepped-wedge pilot with concurrent controls and a nurse-set threshold."},
    {"criterion": "Evidence and outcomes", "score": 2, "rationale": "Reports process outcomes, a null mortality result, and failed thresholds."},
    {"criterion": "Replicability and transferability", "score": 2, "rationale": "Packages the retraining recipe, worksheet, taxonomy, and queries."},
    {"criterion": "Stakes and responsible use", "score": 2, "rationale": "Includes override rights, equity audits, and a named language disparity."}
  ],
  "fit": "A mature operational pilot with credible process results and clear reporting of limits.",
  "flags": ["Manual review: Work email is not from a UC domain (example.com).", "Mortality unchanged; pilot powered for process", "Language disparity remains unresolved"]
}
```

## Reviewer validation

The reviewer is validating the AI triage, not rescoring it.

- Accept includes the submission in the package generated from the bottom of the review page.
- Reject excludes the submission from that package.
- If the decision matches the AI recommendation, record `Agrees with AI`.
- If it differs, record `Overrides AI`. A Reject can override an AI Accept; an Accept can override an AI Reject.

Scores remain read-only in the review page. The optional note is the reviewer's explanation, especially for an override. The package Doc always shows the AI score, AI recommendation, reviewer decision, validation label, score rationales, fit summary, flags, and note.
