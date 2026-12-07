# Report Data Schema

The report builder expects a single JSON object. Save the input as UTF-8 JSON and pass it to `scripts/build_report.py`.

```json
{
  "period": {
    "label": "October 2026",
    "start": "2026-10-01",
    "end": "2026-10-31"
  },
  "workweek_hours": 40,
  "production_split": {
    "ucop": 0.8,
    "ucsd": 0.2
  },
  "weeks": [
    {
      "label": "Oct 1-4",
      "scheduled_ucop_hours": 2.3,
      "scheduled_ucsd_hours": 3.75,
      "external_hours": 0,
      "counts": {
        "building": 0,
        "teaching": 0,
        "advising": 1,
        "governing": 1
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
        "text": "Faculty Finder data integration and AI tagging."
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
- `workweek_hours` must be a positive number. The standard value is `40`.
- `production_split.ucop` and `production_split.ucsd` must sum to `1.0`.
- `weeks` must be in chronological order and contain at least one week.
- Each week must contain `label`, `scheduled_ucop_hours`, `scheduled_ucsd_hours`, `external_hours`, and `counts`.
- All hour values must be nonnegative numbers.
- `scheduled_ucop_hours + scheduled_ucsd_hours + external_hours` must not exceed `workweek_hours`.
- `counts` must contain all four UCSD categories and each count must be a nonnegative integer.
- `definitions` must contain all four primary work types.
- `impact` must contain all four primary work types. Each item needs `text`.
- `sources` is optional and is not rendered in the report.

## Classification guidance

- Use **UCOP/systemwide** for UC AI Steering Committee, working groups, AI event series, Dell Hackathon, and multi-campus UC activities.
- Use **UCSD** for campus AI strategy, OSI/TritonAI, operational AI, Faculty Finder, campus events, and internal UCSD meetings.
- Use **external/professional** for non-UC vendors, consulting, webinars, and outside engagements.
- Use **Building** for tool development, technical integration, implementation, and material changes to campus systems.
- Use **Teaching** for training sessions, enablement materials, installation support, and onboarding.
- Use **Advising** for consultations, office hours, stakeholder guidance, and direct advice to campus partners.
- Use **Strategy** (key `governing`) for governance, strategy, leadership engagement, and campus-level communications.
- If an item spans categories, choose the category that best reflects its primary purpose. Do not double-count.
