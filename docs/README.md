# SeatBook learning notes

SeatBook is a seat booking app for offices. People book a desk for a day, facilitators book for others and for visitors, admins manage floors and rules, and a chatbot can do the simple jobs. It is a learning and demo project, not a production service.

These notes explain how it is built and why, for people who want to learn from the code.

| Read | To learn |
|---|---|
| [Architecture](architecture.md) | The main parts, the folders and the data model |
| [How it works](how-it-works.md) | What happens when someone books, retries, changes a floor plan or signs in |
| [Design decisions](design-decisions.md) | The choices we made, and what each one costs |
| [Work log](work-log.md) | What was built, and when |

## A good way in

1. Follow one request. Start at `POST /bookings` in `backend/api/routes/bookings.py`, then read `book_seat()` in `backend/services/booking_service.py`, then `acquire_booking_slot_locks()` in `backend/repositories/booking_repository.py`.
2. Read `backend/services/idempotency_service.py`. Its opening comment explains the retry design step by step.
3. Read the tests in `backend/tests/booking/`. They show each rule as a small example, and run without a database.

Setup steps are in the [main README](../README.md). If a note and the code disagree, trust the code.
