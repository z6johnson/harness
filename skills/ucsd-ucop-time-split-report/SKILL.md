---
name: ucsd-ucop-time-split-report
description: Create a UCSD-branded monthly UCOP vs UCSD time-split report from calendar, email, and files using a 40-hour workweek and an 80/20 production split. Use for monthly or on-demand UCOP/UCSD workload reporting.
---

# UCSD UCOP/UCSD Time Split Report

Produce one UCSD-branded HTML report that compares UCOP/systemwide work with UCSD work.

## Workflow

1. Determine the reporting period. If the user does not specify one, use the previous calendar month.
2. Gather evidence from Outlook Calendar, Outlook Mail, Google Workspace, and local workspace files. Use scheduled calendar events with explicit start and end times as the primary duration source.
3. Classify each documented item as:
   - **UCOP/systemwide**: UC AI Steering Committee, working groups, AI event/conference series, Dell Hackathon, and other multi-campus UC activities.
   - **UCSD**: campus AI strategy, OSI/TritonAI, operational AI, Faculty Finder, campus events, and internal UCSD meetings.
   - **External/professional**: non-UC vendors, consulting, webinars, and similar outside engagements. Fold this time into UCSD for the final split.
4. Exclude all-day placeholders, personal events, and duplicate calendar entries.
5. Read [references/data-schema.md](references/data-schema.md) and create a JSON input file.
6. Run the builder:

   ```bash
   python3 scripts/build_report.py input.json -o output.html
   ```

7. Preview the result with `html_preview`, then show it with `html_render` when appropriate.
8. Save the final file in the current workspace using this naming pattern:

   ```text
   YYYY-MM-UCOP-UCSD-Time-Split.html
   ```

## Fixed assumptions

- Use a 40-hour workweek.
- Treat UCSD scheduled time as a close proxy for total UCSD workload.
- Treat external/professional time as UCSD work.
- Split remaining production time 80% UCOP / 20% UCSD.

## Constraints

- Use only documented evidence. Do not invent meeting durations, deliverables, or workload estimates.
- Do not treat scheduled meeting time as total workload; the report must apply the fixed production-split model.
- Keep the report focused on the UCOP vs UCSD split. Do not turn it into a general activity or impact report.
- Use the UCSD Decorator 5 shell and official UCSD brand colors.
- Keep wording plain and direct. Avoid editorializing about workload balance.
