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
      "scheduled_ucsd_hours": 3.8,
      "external_hours": 0.0
    }
  ],
  "sources": [
    "Outlook Calendar",
    "Outlook Mail",
    "Google Drive"
  ]
}
```

## Field rules

- `period.label` is the human-readable date range shown in the report.
- `period.start` and `period.end` are ISO dates used only for validation and sorting.
- `workweek_hours` must be a positive number. The standard value is `40`.
- `production_split.ucop` and `production_split.ucsd` must sum to `1.0`.
- `weeks` must be in chronological order and contain at least one week.
- Each week must contain `label`, `scheduled_ucop_hours`, `scheduled_ucsd_hours`, and `external_hours`.
- All hour values must be nonnegative numbers.
- `scheduled_ucop_hours + scheduled_ucsd_hours + external_hours` must not exceed `workweek_hours`.
- `sources` is optional and is not rendered in the report.

## Classification guidance

- Use **UCOP/systemwide** for UC AI Steering Committee, working groups, AI event series, Dell Hackathon, and multi-campus UC activities.
- Use **UCSD** for campus AI strategy, OSI/TritonAI, operational AI, Faculty Finder, campus events, and internal UCSD meetings.
- Use **external/professional** for non-UC vendors, consulting, webinars, and outside engagements.
- If an item spans categories, choose the category that best reflects its primary purpose. Do not double-count.
