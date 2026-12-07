# Report Data Schema

The report builder expects a single JSON object. Save the input as UTF-8 JSON and pass it to `scripts/build_report.py`.

```json
{
  "period": {
    "label": "October 1 - November 4, 2026",
    "start": "2026-10-01",
    "end": "2026-11-04"
  },
  "weeks": [
    {
      "label": "Oct. 1-5",
      "ucop_share": 73.7,
      "counts": {
        "building": 0,
        "teaching": 1,
        "advising": 1,
        "governing": 0
      }
    }
  ],
  "definitions": {
    "building": "Designing, implementing, or materially changing campus tools and technical integrations.",
    "teaching": "Training, enablement, and direct support for people using AI tools.",
    "advising": "Consultations, office hours, and guidance to campus partners.",
    "governing": "Campus-level strategy, governance, leadership engagement, and communications."
  },
  "impact": {
    "building": [
      {
        "text": "AI Transformation: secure document storage, upload workflows, transcript mapping, and AI tagging."
      }
    ],
    "teaching": [],
    "advising": [],
    "governing": []
  }
}
```

## Field rules

- `period.label` is the human-readable date range shown in the report.
- `period.start` and `period.end` are ISO dates used only for sorting and validation.
- `weeks` must be in chronological order.
- Each `counts` object must contain all five category keys.
- Each week must include `ucop_share`, a number from 0 to 100.
- `counts` must contain only the four UCSD categories and each count must be a nonnegative integer.
- The builder scales the four UCSD categories to `100 - ucop_share`, so each bar represents 100% of a full workday.
- `definitions` must contain all four primary work types.
- `impact` must contain all four primary work types. Each item needs `text`.
- `sources` is optional and is not rendered in the report.
- `other` appears in the weekly chart but does not require a definition or impact evidence.

## Classification guidance

- Use **Building** for tool development, technical integration, implementation, and material changes to campus systems.
- Use **Teaching** for training sessions, enablement materials, installation support, and onboarding.
- Use **Advising** for consultations, office hours, stakeholder guidance, and direct advice to campus partners.
- Use **Governing** for governance, strategy, leadership engagement, and campus-level communications.
- Use **Other campus work** for recurring operational syncs, campus participation, and campus-local activity that does not fit the four primary types.
- If an item spans multiple types, choose the type that best reflects the primary purpose of the documented entry. Do not double-count.
