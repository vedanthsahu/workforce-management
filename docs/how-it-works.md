# How it works

## Booking a seat

Two people can press "Book" on the same seat at the same moment. Only one may get it.

```mermaid
sequenceDiagram
    participant A as Person A
    participant B as Person B
    participant API
    participant DB as PostgreSQL
    A->>API: book seat 12 for Monday
    B->>API: book seat 12 for Monday
    API->>DB: A takes the lock (seat 12, Monday)
    API->>DB: B waits for the same lock
    API->>DB: A checks, saves, commits
    Note over DB: the commit releases the lock
    API->>DB: B gets the lock and checks again
    API-->>A: booked
    API-->>B: seat already taken (409)
```

1. The service takes two PostgreSQL advisory locks: first the seat and date, then the person and date. Always in that order, so two requests cannot block each other forever.
2. With the locks held, it checks that the seat is free, not blocked, and that the person has no other booking that day.
3. It saves the booking and the audit entry, then commits. The commit releases the locks.

Partial unique indexes in the schema are a second safety net: one active booking per seat per day, and one per person per day.

A stuck request cannot hold a seat for long. The app sets time limits on waiting for a lock (5 seconds), on one statement (10 seconds) and on a whole or idle transaction (20 seconds).

## Retrying safely

Suppose you press "Book" and the connection drops. Did it work? If the app simply runs the request again, it may book twice or act on something you no longer want.

So the browser sends a unique `Idempotency-Key` with each create or modify request, and the backend writes it to a ledger, the `idempotent_operations` table.

```mermaid
stateDiagram-v2
    [*] --> PENDING: key saved first, in its own commit
    PENDING --> SUCCEEDED: saved together with the booking
    PENDING --> FAILED: the booking was rolled back
```

When the same key arrives again:

| The ledger says | The answer |
|---|---|
| Nothing yet | Do the work |
| `SUCCEEDED` | Return the saved result; do nothing new |
| `FAILED` | Report that failure; a new attempt needs a new key |
| `PENDING`, recent | "Still in progress" |
| Same key, different request | Refuse it |

**When a booking request dies half-way**, its row stays `PENDING`. After 60 seconds, the next lookup for a new booking finds out what really happened. It takes the same locks the original needed, then reads the ledger again. The booking and its `SUCCEEDED` mark are always saved in one commit while holding those locks. So if the locks are free and the row still says `PENDING`, the booking was never saved, and it can safely be marked `FAILED`.

That is proof, not a guess based on how much time has passed.

**What we never do** is run an old booking request again automatically. By then the person may want another seat, floor or office. Cancelling is different: the wish does not change, so cancelling twice simply returns the cancelled booking.

This is an idempotency ledger. It is not two-phase commit, which is a way to commit across several databases.

## Changing a booking

Changing a booking does not overwrite it. The old row becomes `MODIFIED`, and a new row points back to it through `modified_from_booking_id`. The full history stays readable, and you can tell a changed booking from two unrelated ones.

## Visitors

A visit and a seat are two linked records, because they can change separately. A visitor may come without needing a desk, or keep the visit and change the desk.

## Floor plans

```mermaid
stateDiagram-v2
    [*] --> DRAFT: upload an SVG
    DRAFT --> PUBLISHED: publish now
    DRAFT --> SCHEDULED: choose a date
    SCHEDULED --> PUBLISHED: a background job on that date
    PUBLISHED --> ARCHIVED: a newer plan goes live
```

- The upload is parsed and checked against a list of allowed SVG elements and attributes.
- Each shape's ID describes the space. In `BLR-HQ-F02-MR-C6-01`, `MR` means meeting room and `C6` means six people, so nobody has to type that in.
- Only the published plan is used for booking.
- Admins can also block seats for a period without touching the plan. The app first checks for existing bookings.

## Business rules

Limits such as "how many days ahead can I book" are settings stored per organisation, not numbers in the code. Examples are `booking.max_advance_days.employee`, `blocked_seats.max_advance_days` and `chatbot.employee_access_enabled`.

One value is deliberately not stored. The minimum notice for a new floor plan is calculated each time from two other rules, so it can never be out of date.

## Signing in

1. The user signs in with Microsoft, and the backend checks the signature on the ID token.
2. On the first sign-in, the account is created from the company directory: name, manager, department and team.
3. The backend sets an access token and a refresh token in cookies.
4. While someone is active, their session is extended, but it is written to the database at most once a minute instead of on every click.

When someone's role changes, all their sessions end, so an old role cannot live on in a token.

If a person edits their own phone number or office location, their value wins. The directory only fills in blanks.

## The chatbot

The chatbot does not use a language model. It cleans up the text, matches it to a known intent, picks out dates and places, and leads the user through menus. To act, it calls the same service functions as the website, as the same signed-in user.

## E-mail and audit

- E-mails share one set of templates. A missing value raises an error instead of sending a blank.
- Important actions add a row to `audit_logs`: who, what, when, and the values before and after. Passwords, tokens and similar values are hidden before an admin sees them.
