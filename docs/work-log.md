# Work log

SeatBook was built by a small team. Dates come from the Git history, and only the main steps are listed.

## 2026

| When | What |
|---|---|
| May | First screens and API: dashboard, seat booking, change and cancel, floor plan upload, roles, e-mails |
| June | Offices, buildings and amenities; booking for colleagues and visitors; code reorganised into feature folders |
| August | Automatic checks on GitHub; chatbot connected; bulk seat editing; audit log screens |
| Early September | New floor plan code; chatbot moved to the shared database; admin analytics |
| 10–15 September | Scheduled floor plans; business rules per organisation; blocked seats |
| 16–25 September | Profile skills and bio; blocked seat dashboard; checks on configuration values |
| 30 September | Time zone fixes for scheduled floor plans |
| 6 October | Room size read from the floor plan's shape IDs |
| 16–17 October | Chatbot built into the main app; it uses saved location preferences |
| 19 October | Ownership rules: who may change an existing booking |
| 21 October | Chatbot uses the main app's sign-in and database connection |
| 28 October | Clearer error messages and a connection-failure screen |
| 30 October | First version of safe retries for new bookings; race fix for visitor bookings |
| 5 November | The app can prove what happened to an abandoned booking request |
| 10 November | Safe retries for changed bookings; the browser sends retry keys |
| 14 November | Stricter SVG checks; origin check on changes; database schema baseline |
| 25 December | General clean-up and example data; accurate overdue check-out count; race tests on a real PostgreSQL |

## Ideas for next

- Cache places, floor plans and amenities, never seat availability
- Set up the database from empty with one command
- Load the heavy office pages in parts
- Measure page times before and after each speed change

## Adding to this log

Add one line per finished piece, with its real date: what changed, and what you learned. Leave out names, addresses, secrets and open security problems, because this repository is public.
