---
name: ucsd-monthly-activity-report
description: Create a UC San Diego campus-local monthly activity report with weekly UCSD/UCOP distribution and work-activity views in one branded HTML file. Use for monthly or on-demand reporting when the user asks for a UCSD campus activity report.
---

# UCSD Monthly Activity Report

Produce one self-contained HTML report with two sections:

1. **Work distribution by week**: equal-length stacked bars showing UCSD work types and UCOP work as a share of a full workday for each week.
2. **Work activity by category**: definitions for Building, Teaching, Advising, and Governing, paired with specific documented outputs.

## Workflow

1. Determine the reporting period. If the user does not specify one, use the previous calendar month. If the user asks for on-demand reporting, use the dates they provide.
2. Gather evidence from Outlook Calendar, Outlook Mail, Google Workspace, and Harness Memory. Exclude UCOP/systemwide work, external consulting, and personal events unless the user explicitly asks to include them.
3. Classify each documented item into exactly one of:
   - **Building**: designing, implementing, or materially changing campus tools and technical integrations.
   - **Teaching**: training, enablement, and direct support for people using AI tools.
   - **Advising**: consultations, office hours, and guidance to campus partners.
   - **Governing**: campus-level strategy, governance, leadership engagement, and communications.
   - **UCOP**: systemwide or UC Office of the President work, represented by the grey segment.
4. Read [references/data-schema.md](references/data-schema.md) and construct a JSON input file matching that schema.
5. Run the builder:

   ```bash
   python3 scripts/build_report.py input.json -o output.html
   ```

6. Preview the result with `html_preview`, then show it with `html_render`.
7. Save the final file in the current workspace using this naming pattern:

   ```text
   YYYY-MM-UCSD-Campus-Activity-Report.html
   ```

## Constraints

- Use only documented evidence. Do not invent outcomes, metrics, or downstream impact.
- Do not display parenthetical source labels in the generated report.
- Do not present activity volume as impact or time allocation.
- The weekly distribution chart must represent 100% of a full workday. Use `ucop_share` for the UCOP segment and scale the four UCSD categories to the remaining share.
- Keep wording plain and direct. Avoid marketing language and vague claims such as “real progress.”
- Use UC San Diego brand colors and typography in the generated HTML:
  - Navy: `#182B49`
  - Blue: `#00629B`
  - Gold: `#C69214`
  - Turquoise: `#00C6D7`
  - Fonts: Source Sans 3 and Teko
- The weekly bars must be equal length so they show distribution, not volume.
- Do not add an explanatory footer beneath the weekly chart.
