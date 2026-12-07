#!/usr/bin/env python3
"""Build a UCSD-branded UCOP vs UCSD time-split report."""

import argparse
import html
import json
from pathlib import Path


def escape(value):
    return html.escape(str(value), quote=True)


def load_data(path):
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def validate(data):
    required_top = {"period", "workweek_hours", "production_split", "weeks"}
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
        required_week = {"label", "scheduled_ucop_hours", "scheduled_ucsd_hours", "external_hours"}
        missing_week = required_week - week.keys()
        if missing_week:
            raise ValueError(f"week {index} is missing: {', '.join(sorted(missing_week))}")

        values = [week["scheduled_ucop_hours"], week["scheduled_ucsd_hours"], week["external_hours"]]
        if any(not isinstance(value, (int, float)) or value < 0 for value in values):
            raise ValueError(f"week {index} hour values must be nonnegative numbers")

        if sum(values) > workweek:
            raise ValueError(f"week {index} scheduled time exceeds workweek_hours")


def calculate_week(week, workweek, split):
    scheduled_ucop = week["scheduled_ucop_hours"]
    scheduled_ucsd = week["scheduled_ucsd_hours"]
    external = week["external_hours"]

    scheduled_ucsd_incl_external = scheduled_ucsd + external
    production = workweek - scheduled_ucop - scheduled_ucsd_incl_external

    ucop_production = production * split["ucop"]
    ucsd_production = production * split["ucsd"]

    total_ucop = scheduled_ucop + ucop_production
    total_ucsd = scheduled_ucsd_incl_external + ucsd_production

    return {
        "label": week["label"],
        "scheduled_ucop": scheduled_ucop,
        "scheduled_ucsd": scheduled_ucsd,
        "external": external,
        "scheduled_ucsd_incl_external": scheduled_ucsd_incl_external,
        "production": production,
        "ucop_production": ucop_production,
        "ucsd_production": ucsd_production,
        "total_ucop": total_ucop,
        "total_ucsd": total_ucsd,
        "ucop_share": total_ucop / workweek * 100,
        "ucsd_share": total_ucsd / workweek * 100,
    }


def calculate_month(weeks, workweek):
    count = len(weeks)
    total_ucop = sum(week["total_ucop"] for week in weeks) / count
    total_ucsd = sum(week["total_ucsd"] for week in weeks) / count

    return {
        "total_ucop": total_ucop,
        "total_ucsd": total_ucsd,
        "ucop_share": total_ucop / workweek * 100,
        "ucsd_share": total_ucsd / workweek * 100,
    }


def format_hours(value):
    return f"{value:.1f}"


def format_percent(value):
    return f"{value:.1f}%"


def build_week_row(week):
    return f"""
      <tr>
        <th scope="row">{escape(week["label"])}</th>
        <td class="text-right">{format_hours(week["scheduled_ucop"])} hrs</td>
        <td class="text-right">{format_hours(week["scheduled_ucsd_incl_external"])} hrs</td>
        <td class="text-right">{format_hours(week["ucop_production"])} / {format_hours(week["ucsd_production"])}</td>
        <td class="text-right">{format_hours(week["total_ucop"])} hrs</td>
        <td class="text-right">{format_hours(week["total_ucsd"])} hrs</td>
        <td class="text-right">{format_percent(week["ucop_share"])}</td>
        <td class="text-right">{format_percent(week["ucsd_share"])}</td>
      </tr>
"""


def build_progress(month):
    ucop_width = month["ucop_share"]
    ucsd_width = month["ucsd_share"]

    return f"""
          <div class="progress" role="progressbar" aria-label="UCOP versus UCSD workload split">
            <div class="progress-bar progress-ucop" style="width:{ucop_width:.1f}%" aria-valuenow="{ucop_width:.1f}" aria-valuemin="0" aria-valuemax="100">
              <span class="sr-only">UCOP {format_percent(ucop_width)}</span>
            </div>
            <div class="progress-bar progress-ucsd" style="width:{ucsd_width:.1f}%" aria-valuenow="{ucsd_width:.1f}" aria-valuemin="0" aria-valuemax="100">
              <span class="sr-only">UCSD {format_percent(ucsd_width)}</span>
            </div>
          </div>
          <dl class="dl-horizontal summary-list">
            <dt>UCOP/systemwide</dt>
            <dd><strong>{format_hours(month["total_ucop"])} hrs/week</strong> — {format_percent(month["ucop_share"])}</dd>
            <dt>UCSD, including external</dt>
            <dd><strong>{format_hours(month["total_ucsd"])} hrs/week</strong> — {format_percent(month["ucsd_share"])}</dd>
          </dl>
"""


def build_html(data, weeks, month):
    week_rows = "".join(build_week_row(week) for week in weeks)
    progress = build_progress(month)
    period_label = escape(data["period"]["label"])

    return f"""<!doctype html>
<html lang="en-US" class="no-js">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>UCOP vs UCSD Time Split — UC San Diego</title>
  <link href="//cdn.ucsd.edu/cms/decorator-5/styles/bootstrap.min.css" rel="stylesheet">
  <link href="//cdn.ucsd.edu/cms/decorator-5/styles/base.min.css" rel="stylesheet">
  <style>
    .progress-ucop {{ background-color: #00629b; }}
    .progress-ucsd {{ background-color: #ffcd00; color: #182b49; }}
    .summary-list {{ margin-top: 18px; }}
    .summary-list dt {{ font-weight: 700; }}
    .report-table th {{ white-space: nowrap; }}
    .report-table td {{ vertical-align: middle; }}
    .methodology-list {{ margin-top: 12px; }}
  </style>
</head>
<body>
  <header class="layout-header">
    <a class="sr-only" href="#main-content">Skip to main content</a>
    <section class="layout-title" aria-label="UC San Diego">
      <div class="layout-container container">
        <a class="title-header title-header-large" href="/">UC San Diego</a>
        <a class="title-header title-header-short" href="/">UCSD</a>
        <a class="title-logo" href="https://www.ucsd.edu">UC San Diego</a>
      </div>
    </section>
  </header>

  <nav class="navbar navbar-default navbar-static-top" role="navigation">
    <div class="container">
      <div class="navbar-header">
        <button type="button" class="navbar-toggle" data-toggle="collapse" data-target="#site-nav" aria-expanded="false" aria-controls="site-nav">
          <span class="sr-only">Toggle navigation</span>
          <div class="col-sm-1 mobile-nav-bars">
            <span class="icon-bar"></span>
            <span class="icon-bar"></span>
            <span class="icon-bar"></span>
          </div>
          <div class="col-sm-1 mobile-nav-icon">MENU</div>
        </button>
        <div class="col-sm-4 pull-right visible-xs-block">
          <img src="https://cdn.ucsd.edu/developer/decorator/5.0.2/img/ucsd-footer-logo-white.png" alt="UC San Diego" class="img-responsive header-logo">
        </div>
      </div>
      <div class="collapse navbar-collapse" id="site-nav">
        <ul class="nav navbar-nav">
          <li class="active"><a href="#main-content">Time Split Report</a></li>
        </ul>
      </div>
    </div>
  </nav>

  <main class="layout-main" id="main-content" role="main">
    <div class="container">
      <ol class="breadcrumb breadcrumbs-list" aria-label="Breadcrumb">
        <li><a href="https://ucsd.edu">Home</a></li>
        <li class="active">UCOP vs UCSD Time Split</li>
      </ol>

      <h1 class="page-header">UCOP vs UCSD Time Split</h1>
      <p class="lead">Monthly workload comparison for {period_label}, using scheduled time plus the agreed production-work model.</p>

      <div class="row">
        <section class="main-section col-md-8" aria-label="Main Content">
          <div class="panel panel-default">
            <div class="panel-heading">
              <h2 class="panel-title">Overall split</h2>
            </div>
            <div class="panel-body">
              {progress}
            </div>
          </div>

          <div class="panel panel-default">
            <div class="panel-heading">
              <h2 class="panel-title">Week-by-week breakdown</h2>
            </div>
            <div class="table-responsive">
              <table class="table table-striped table-hover report-table">
                <thead>
                  <tr>
                    <th scope="col">Week</th>
                    <th scope="col" class="text-right">Scheduled UCOP</th>
                    <th scope="col" class="text-right">UCSD incl. external</th>
                    <th scope="col" class="text-right">Production split</th>
                    <th scope="col" class="text-right">Total UCOP</th>
                    <th scope="col" class="text-right">Total UCSD</th>
                    <th scope="col" class="text-right">UCOP %</th>
                    <th scope="col" class="text-right">UCSD %</th>
                  </tr>
                </thead>
                <tbody>
{week_rows}
                </tbody>
              </table>
            </div>
          </div>

          <div class="alert alert-info" role="alert">
            <strong>Interpretation:</strong> Under the fixed 40-hour model, UCOP/systemwide work is the larger share of total workload, even when UCSD accounts for more scheduled meeting time.
          </div>
        </section>

        <aside class="sidebar-section col-md-4" role="complementary" aria-label="Methodology">
          <div class="panel panel-default">
            <div class="panel-heading">
              <h2 class="panel-title">Methodology</h2>
            </div>
            <div class="panel-body">
              <ul class="methodology-list">
                <li>Primary duration source: calendar events with explicit start and end times.</li>
                <li>UCOP/systemwide includes AI Steering Committee, working groups, AI event series, Dell Hackathon, and multi-campus UC work.</li>
                <li>UCSD includes campus AI strategy, OSI/TritonAI, operational AI, Faculty Finder, campus events, and internal UCSD meetings.</li>
                <li>External/professional time is folded into UCSD.</li>
                <li>All-day placeholders and personal events are excluded.</li>
                <li>Remaining production time is split 80% UCOP / 20% UCSD.</li>
              </ul>
            </div>
          </div>

          <div class="panel panel-default">
            <div class="panel-heading">
              <h2 class="panel-title">Monthly average</h2>
            </div>
            <div class="panel-body">
              <dl>
                <dt>UCOP/systemwide</dt>
                <dd>{format_hours(month["total_ucop"])} hrs/week</dd>
                <dt>UCSD, including external</dt>
                <dd>{format_hours(month["total_ucsd"])} hrs/week</dd>
              </dl>
            </div>
          </div>
        </aside>
      </div>
    </div>
  </main>

  <footer class="footer">
    <div class="container">
      <div class="row">
        <div class="col-sm-8">
          <p>
            <span>UC San Diego 9500 Gilman Dr. La Jolla, CA 92093 (858) 534-2230</span>
            <span>Copyright &copy; 2026 Regents of the University of California. All rights reserved.</span>
          </p>
          <ul class="footer-links">
            <li><a href="https://accessibility.ucsd.edu/">Accessibility</a></li>
            <li><a href="https://ucsd.edu/about/privacy.html">Privacy</a></li>
            <li><a href="https://ucsd.edu/about/terms-of-use.html">Terms of Use</a></li>
          </ul>
        </div>
        <div class="col-sm-4">
          <img src="https://cdn.ucsd.edu/developer/decorator/5.0.2/img/ucsd-footer-logo-white.png" alt="UC San Diego" class="img-responsive footer-logo">
        </div>
      </div>
    </div>
  </footer>

</body>
</html>
"""


def main():
    parser = argparse.ArgumentParser(description="Build a UCSD-branded UCOP/UCSD time-split report")
    parser.add_argument("input", type=Path, help="Path to the JSON input file")
    parser.add_argument("-o", "--output", type=Path, required=True, help="Path to the HTML output file")
    args = parser.parse_args()

    data = load_data(args.input)
    validate(data)

    workweek = data["workweek_hours"]
    split = data["production_split"]
    weeks = [calculate_week(week, workweek, split) for week in data["weeks"]]
    month = calculate_month(weeks, workweek)
    html_output = build_html(data, weeks, month)

    args.output.write_text(html_output, encoding="utf-8")


if __name__ == "__main__":
    main()
