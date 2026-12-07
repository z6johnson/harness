---
name: ucsd-monthly-workload-activity-report
description: Create a UCSD-branded monthly workload and campus activity report by chaining UCOP/UCSD time-split analysis into the existing UCSD monthly activity-report visual. Use for monthly or on-demand workload and activity reporting.
---

# UCSD Monthly Workload and Activity Report

Produce one UCSD-branded HTML report that combines:

1. **Work distribution by week**: the existing campus activity visual, with UCOP shown as its own segment.
2. **Work activity by category**: the existing Building, Teaching, Advising, and Strategy views.

The UCOP share is calculated from the time-split model, then rendered using the existing `ucsd-monthly-activity-report` visual.

## Workflow

1. Determine the reporting period. If the user does not specify one, use the previous calendar month.
2. Gather evidence from Outlook Calendar, Outlook Mail, Google Workspace, and local workspace files.
3. Use scheduled calendar events with explicit start and end times as the primary duration source.
4. Classify each documented item as:
   - **UCOP/systemwide**: UC AI Steering Committee, working groups, AI event/conference series, Dell Hackathon, and other multi-campus UC activities.
   - **UCSD**: campus AI strategy, OSI/TritonAI, operational AI, Faculty Finder, campus events, and internal UCSD meetings.
   - **External/professional**: non-UC vendors, consulting, webinars, and similar outside engagements. Fold this time into UCSD for the final split.
5. Classify UCSD work into:
   - **Building**: designing, implementing, or materially changing campus tools and technical integrations.
   - **Teaching**: training, enablement, and direct support for people using AI tools.
   - **Advising**: consultations, office hours, and guidance to campus partners.
   - **Strategy**: campus-level strategy, governance, leadership engagement, and communications. Stored under the `governing` key.
6. Read [references/data-schema.md](references/data-schema.md) and create a JSON input file.
7. Populate each `impact` category with all documented, specific activity summaries available from calendar, mail, and files. Do not compress multiple projects, consultations, trainings, or governance items into one generic bullet unless no more detail is available.
8. Run the builder:

   ```bash
   python3 scripts/build_report.py input.json -o output.html
   ```

9. Preview the result with `html_preview`, then show it with `html_render` when appropriate.
10. Save the final file in the current workspace using this naming pattern:

   ```text
   YYYY-MM-UCSD-Workload-Activity-Report.html
   ```

## Fixed assumptions

- Use a 40-hour workweek.
- Treat UCSD scheduled time as a close proxy for total UCSD workload.
- Treat external/professional time as UCSD work.
- Split remaining production time 80% UCOP / 20% UCSD.

## Constraints

- Use only documented evidence. Do not invent meeting durations, deliverables, or workload estimates.
- Do not treat scheduled meeting time as total workload; the report must apply the fixed production-split model.
- Do not create a separate time-split HTML report. Chain the calculated UCOP share into this activity report.
- Use the existing UCSD monthly activity-report visual. Do not invent a second visual style.
- Keep wording plain and direct. Avoid editorializing about workload balance.
