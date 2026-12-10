# School Operations development roadmap

## Current phase — Upcoming and Ongoing schedules

- Use the website as the operational schedule. Develop the spreadsheet-style and compact views against one fictional arrangement model.
- Keep arrangement stages separate from daily trip statuses. Track assignments, recurring weekdays, locations, instructions, and pricing on the arrangement.
- Keep the existing Daily Trips mock workflow. Retain browser-local Excel and CSV import under Settings for reference and occasional use.

## Next phase — Confirm authorised quotation access

- Confirm the authorised portal quotation endpoint, authentication, pagination, and permitted data handling with the integration owner.
- Document quotation fields and sample types for transport dates, weekdays, pickup and drop-off, vehicle, pax, instructions, prices, and assignments.
- Keep integration credentials on the server, using an approved secret store or environment configuration.

## Later phase — Review quotations in the hub

- Retrieve authorised quotations and extract candidate transportation fields into a staff review flow.
- Let staff inspect the source, correct missing or ambiguous information, and approve or reject a candidate before it becomes an arrangement.
- Define when approved arrangements enter Upcoming and move to Ongoing. Publish them to the website schedule.
- Keep Daily Trips integration separate. Confirm the individual trip contract before replacing the existing mock provider.

## Future operations work

- Evaluate recurring trip generation, reconciliation, and financial workflows as separate phases.
