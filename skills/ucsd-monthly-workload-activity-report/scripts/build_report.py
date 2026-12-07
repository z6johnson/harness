#!/usr/bin/env python3
"""Build a UCSD monthly workload and campus activity report as one HTML file."""

import argparse
import html
import json
import sys
from pathlib import Path


CATEGORIES = [
    ("building", "Building", "#00629B"),
    ("teaching", "Teaching", "#C69214"),
    ("advising", "Advising", "#00C6D7"),
    ("governing", "Strategy", "#182B49"),
    ("ucop", "UCOP", "#8C96A3"),
]

PRIMARY_CATEGORIES = ["building", "teaching", "advising", "governing"]


def active_keys(data):
    """Return the UCSD categories that have documented activity in the period."""
    documented_hours = {
        key
        for week in data["weeks"]
        for key, value in week["counts"].items()
        if value > 0
    }
    documented_impact = {
        key for key in PRIMARY_CATEGORIES if data["impact"][key]
    }
    return documented_hours | documented_impact


def escape(value):
    return html.escape(str(value), quote=True)


def load_data(path):
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def validate(data):
    required_top = {
        "period",
        "workweek_hours",
        "production_split",
        "weeks",
        "definitions",
        "impact",
    }
    missing = required_top - data.keys()
    if missing:
        raise ValueError(f"Missing top-level fields: {', '.join(sorted(missing))}")

    period = data["period"]
    if not {"label", "start", "end"} <= period.keys():
        raise ValueError("period must contain label, start, and end")

    workweek = data["workweek_hours"]
    if not isinstance(workweek, (int, float)) or workweek <= 0:
        raise ValueError("workweek_hours must be a positive number")

    split = data["production_split"]
    if not {"ucop", "ucsd"} <= split.keys():
        raise ValueError("production_split must contain ucop and ucsd")
    if abs((split["ucop"] + split["ucsd"]) - 1.0) > 0.0001:
        raise ValueError("production_split values must sum to 1.0")

    if not data["weeks"]:
        raise ValueError("weeks must contain at least one week")

    for index, week in enumerate(data["weeks"], start=1):
        required_week = {
            "label",
            "scheduled_ucop_hours",
            "scheduled_ucsd_hours",
            "external_hours",
            "counts",
        }
        missing_week = required_week - week.keys()
        if missing_week:
            raise ValueError(f"week {index} is missing: {', '.join(sorted(missing_week))}")

        hour_values = [
            week["scheduled_ucop_hours"],
            week["scheduled_ucsd_hours"],
            week["external_hours"],
        ]
        if any(not isinstance(value, (int, float)) or value < 0 for value in hour_values):
            raise ValueError(f"week {index} hour values must be nonnegative numbers")

        if sum(hour_values) > workweek:
            raise ValueError(f"week {index} scheduled time exceeds workweek_hours")

        counts = week["counts"]
        for key in PRIMARY_CATEGORIES:
            if key not in counts:
                raise ValueError(f"week {index} counts missing '{key}'")
            value = counts[key]
            if not isinstance(value, int) or value < 0:
                raise ValueError(f"week {index} count for '{key}' must be a nonnegative integer")

        if sum(counts[key] for key in PRIMARY_CATEGORIES) == 0:
            raise ValueError(f"week {index} has no documented UCSD entries")

    for key in PRIMARY_CATEGORIES:
        if key not in data["definitions"]:
            raise ValueError(f"definitions missing '{key}'")
        if key not in data["impact"]:
            raise ValueError(f"impact missing '{key}'")
        if not isinstance(data["impact"][key], list):
            raise ValueError(f"impact '{key}' must be a list")
        for item in data["impact"][key]:
            if not isinstance(item, dict) or "text" not in item:
                raise ValueError(f"impact '{key}' contains an item without text")


def calculate_ucop_share(week, workweek, split):
    scheduled_ucop = week["scheduled_ucop_hours"]
    scheduled_ucsd = week["scheduled_ucsd_hours"]
    external = week["external_hours"]

    scheduled_ucsd_incl_external = scheduled_ucsd + external
    production = workweek - scheduled_ucop - scheduled_ucsd_incl_external

    ucop_production = production * split["ucop"]
    total_ucop = scheduled_ucop + ucop_production

    return total_ucop / workweek * 100


def percentages(week, ucop_share):
    counts = week["counts"]
    total = sum(counts.values())
    ucsd_share = 100 - ucop_share
    raw = {key: (value / total) * ucsd_share for key, value in counts.items()}
    raw["ucop"] = ucop_share
    rounded = {key: round(value, 1) for key, value in raw.items()}
    difference = round(100 - sum(rounded.values()), 1)
    if difference:
        largest = max(raw, key=raw.get)
        rounded[largest] = round(rounded[largest] + difference, 1)
    return rounded


def build_weekly_section(data, ucop_shares):
    active = active_keys(data)
    rows = []
    for week, ucop_share in zip(data["weeks"], ucop_shares):
        segments = []
        widths = percentages(week, ucop_share)
        for key, _, color in CATEGORIES:
            if key in PRIMARY_CATEGORIES and key not in active:
                continue
            width = widths[key]
            if width <= 0:
                continue
            segments.append(
                f'<span class="segment {key}" style="width:{width}%; background:{color}"></span>'
            )
        rows.append(
            '<div class="week-row">'
            f'<span class="week-label">{escape(week["label"])}</span>'
            f'<div class="bar">{"".join(segments)}</div>'
            "</div>"
        )

    legend = "".join(
        f'<span class="legend-item"><span class="swatch" style="background:{color}"></span>{label}</span>'
        for key, label, color in CATEGORIES
        if key not in PRIMARY_CATEGORIES or key in active
    )

    return f"""
<section class="view">
  <p class="eyebrow">UC San Diego campus-local activity</p>
  <h1>Work distribution by week</h1>
  <p class="subtitle">{escape(data["period"]["label"])}</p>
  <div class="legend">{legend}</div>
  <div class="chart">{"".join(rows)}</div>
</section>
"""


def build_impact_section(data):
    active = active_keys(data)
    rows = []
    for key, label, color in CATEGORIES[:-1]:
        if key not in active:
            continue
        evidence_items = []
        for item in data["impact"][key]:
            text = escape(item["text"])
            evidence_items.append(f"<li>{text}</li>")

        rows.append(
            '<div class="impact-row">'
            f'<div class="impact-category"><span class="swatch" style="background:{color}"></span>{label}</div>'
            f'<p class="definition">{escape(data["definitions"][key])}</p>'
            f"<ul>{''.join(evidence_items)}</ul>"
            "</div>"
        )

    return f"""
<section class="view">
  <p class="eyebrow">UC San Diego campus-local activity</p>
  <h1>Work activity by category</h1>
  <p class="subtitle">{escape(data["period"]["label"])}</p>
  <div class="impact-grid">{"".join(rows)}</div>
</section>
"""


def build_html(data, ucop_shares):
    weekly = build_weekly_section(data, ucop_shares)
    impact = build_impact_section(data)
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>UCSD Workload and Activity Report</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Source+Sans+3:ital,wght@0,400;0,600;0,700;1,400&family=Teko:wght@500;600&display=swap" rel="stylesheet">
  <style>
    :root {{
      --ucsd-navy: #182B49;
      --ucsd-blue: #00629B;
      --ucsd-gold: #C69214;
      --ucsd-turquoise: #00C6D7;
      --ucsd-rule: #D7DCE2;
      --ucsd-muted: #5A6572;
      --other-work: #8C96A3;
    }}
    * {{ box-sizing: border-box; }}
    html, body {{ margin: 0; padding: 0; }}
    body {{
      font-family: "Source Sans 3", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      color: var(--ucsd-navy);
      background: #fff;
    }}
    .view {{
      border: 1px solid var(--ucsd-rule);
      border-radius: 8px;
      padding: 24px;
      margin-bottom: 28px;
      background: #fff;
    }}
    .eyebrow {{
      font-size: 13px;
      font-weight: 700;
      letter-spacing: .08em;
      text-transform: uppercase;
      color: var(--ucsd-blue);
      margin: 0 0 6px;
    }}
    h1 {{
      font-family: "Teko", "Source Sans 3", sans-serif;
      font-size: 34px;
      line-height: 1;
      font-weight: 600;
      margin: 0 0 8px;
    }}
    .subtitle {{
      font-size: 15px;
      color: var(--ucsd-muted);
      margin: 0 0 20px;
    }}
    .legend {{
      display: flex;
      flex-wrap: wrap;
      gap: 12px 20px;
      margin: 0 0 22px;
      font-size: 13px;
      font-weight: 600;
      color: var(--ucsd-muted);
    }}
    .legend-item {{
      display: flex;
      align-items: center;
      gap: 7px;
    }}
    .swatch {{
      width: 11px;
      height: 11px;
      border-radius: 3px;
      flex: none;
    }}
    .chart {{
      display: grid;
      grid-template-columns: 112px 1fr;
      gap: 14px 12px;
      align-items: center;
    }}
    .week-row {{
      display: contents;
    }}
    .week-label {{
      font-size: 13px;
      font-weight: 700;
      color: var(--ucsd-muted);
      text-align: right;
      line-height: 1.2;
    }}
    .bar {{
      display: flex;
      width: 100%;
      height: 20px;
      border-radius: 4px;
      overflow: hidden;
      background: var(--ucsd-rule);
    }}
    .segment {{
      height: 100%;
    }}
    .segment + .segment {{
      border-left: 1px solid #fff;
    }}
    .impact-grid {{
      display: grid;
      grid-template-columns: 140px 1fr 2.2fr;
      gap: 28px;
      border-top: 1px solid var(--ucsd-rule);
    }}
    .impact-row {{
      display: contents;
    }}
    .impact-category {{
      display: flex;
      align-items: flex-start;
      gap: 14px;
      font-family: "Teko", "Source Sans 3", sans-serif;
      font-size: 22px;
      font-weight: 600;
      line-height: 1;
      padding-top: 20px;
    }}
    .definition {{
      font-size: 14px;
      line-height: 1.45;
      color: var(--ucsd-muted);
      padding-top: 20px;
      margin: 0;
    }}
    .impact-grid ul {{
      margin: 0;
      padding: 20px 8px 20px 28px;
      font-size: 14px;
      line-height: 1.65;
      border-bottom: 1px solid var(--ucsd-rule);
      overflow-wrap: anywhere;
    }}
    .impact-grid li {{
      margin-bottom: 6px;
    }}
    .impact-grid li:last-child {{
      margin-bottom: 0;
    }}
    .note {{
      margin-top: 20px;
      font-size: 14px;
      line-height: 1.5;
      color: var(--ucsd-muted);
      border-top: 1px solid var(--ucsd-rule);
      padding-top: 14px;
    }}
    @media (max-width: 720px) {{
      .view {{ padding: 18px; }}
      h1 {{ font-size: 28px; }}
      .chart {{ grid-template-columns: 84px 1fr; gap: 12px 8px; }}
      .week-label {{ font-size: 12px; }}
      .bar {{ height: 16px; }}
      .impact-grid {{ grid-template-columns: 1fr; gap: 6px; }}
      .impact-category {{ padding-top: 16px; }}
      .definition {{ padding-top: 0; margin-bottom: 8px; }}
      .impact-grid ul {{ padding-top: 0; padding-bottom: 16px; }}
    }}
  </style>
</head>
<body>
  <main>
    {weekly}
    {impact}
  </main>
</body>
</html>
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="Path to the report JSON file")
    parser.add_argument("-o", "--output", type=Path, required=True, help="Path to the output HTML file")
    args = parser.parse_args()

    try:
        data = load_data(args.input)
        validate(data)
        workweek = data["workweek_hours"]
        split = data["production_split"]
        ucop_shares = [
            calculate_ucop_share(week, workweek, split)
            for week in data["weeks"]
        ]
        args.output.write_text(build_html(data, ucop_shares), encoding="utf-8")
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
