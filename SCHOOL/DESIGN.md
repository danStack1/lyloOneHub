# School Operations design guide

Use this guide for future School Operations pages. Keep new layouts and components aligned with the Master Schedule dashboard.

## Application layout

- Use a white main surface and a persistent left workspace sidebar on desktop. The default sidebar width is 220 px.
- Organise the sidebar around the workspace destinations. Blue text and a light-blue background identify the active page. Pair line icons with visible labels.
- Start each page with a 24 px heading and a short description where it adds context. Keep secondary actions in the heading row where space permits.
- In Upcoming and Ongoing, use three assignment summary cards, shared filters, and a Table/Compact control. Freeze recurring days and the project name in the scrollable table. Keep the status palette for individual trips and use a separate amber treatment for arrangement warnings.
- In Master Schedule, keep the order as heading, summary cards, spreadsheet import, search and filters, and schedule records.
- Use four summary columns on wide screens and two on narrower screens for Daily Trips and Master Schedule. Keep navigation available on phones by wrapping the links above the main area.

## Colour palette

| Role | Value |
| --- | --- |
| Main surface | `#FFFFFF` |
| Sidebar and muted surfaces | `#F7F8FA` |
| Borders | `#E2E8F0` |
| Primary action and focus | `#2563EB` |
| Active navigation background | `#E8EFFF` |
| Primary text | `#1E293B` |
| Secondary text | `#64748B` |

Use the CSS custom properties in `style.css`. Use subtle 1 px borders and an 8 px corner radius on standard panels, controls and record cards. Use solid fills for primary actions.

## Typography and spacing

- Use Inter when available locally, with system sans-serif fallbacks. The standard size is 14 px with a 1.45 line height.
- Use 24 px page headings, 21 px summary values, and 12–13 px labels and metadata. Use tabular numerals for trip times and summary counts.
- Use 4, 8, 12, 16 and 24 px for common spacing. Keep control heights around 32–34 px and collapsed record cards around 49 px on desktop.
- Preserve line breaks in imported trip details and remarks. Allow long values to wrap.

## Statuses and warnings

| Status | Background | Text |
| --- | --- | --- |
| Pending | `#FEF3C7` | `#92400E` |
| Complete | `#DCFCE7` | `#166534` |
| Void | `#FEE2E2` | `#991B1B` |
| Other imported statuses | `#F1F5F9` | `#475569` |

Show the imported status text in a pill. Summary cards count the selected worksheet before search or filters. Match Pending, Complete and Void by case-insensitive exact wording after trimming surrounding whitespace. Show a missing driver as a separate warning icon and an assignment label. Highlight important internal remarks inside the expanded record.

## Reusable components

- **Sidebar link.** Use a line icon and text label, with `aria-current="page"` on the active destination.
- **Summary card.** Use a short label and a live count derived from the data.
- **Import bar.** Show file name, record count and one primary import action. Put worksheet selection and column mapping below the bar when applicable.
- **Search and filters.** Use a full-width search field, followed by labelled selects for filters and sort order. Keep matching counts distinct from imported totals.
- **Expandable record.** Use a full-width button with time, trip identity, recurring days, driver, status and an expansion chevron. Use `aria-expanded` and `aria-controls`. Use a definition grid for the operational details and an expandable source-field view for all original values.
- **Empty state.** Use a compact bordered panel with a brief explanation and the next available action.
- **Accessibility.** Keep keyboard focus visible. Pair colour with text or a labelled icon, and use status regions for import feedback and changing counts.
