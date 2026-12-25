# Design decisions

Every choice here has a cost. Knowing the cost is the useful part.

| Decision | Why | What it costs |
|---|---|---|
| Write SQL by hand, no ORM at runtime | Booking depends on knowing exactly when a lock starts and ends | More code to write and review |
| Use advisory locks for booking | They lock an idea, "seat 12 on Monday", even when no row exists yet | Every path that books must take them, in the same order |
| Keep unique indexes as well | If a path ever misses the locks, the database still refuses a double booking | Two mechanisms to understand |
| Save the retry key in its own commit first | A crash still leaves a trace to check | One extra write per booking |
| Record failures in a separate commit | A rollback would erase the failure too | The failure note itself can be lost in a rare crash |
| Never repeat an old booking request | The person may have changed their mind | They sometimes have to press the button again |
| Say "in progress" when the result is unknown | A wrong "done" or "failed" is worse than waiting | A less helpful message in rare cases |
| Let a status check settle a dead request | No separate clean-up job is needed | A `GET` that can write, which is unusual |
| A changed booking becomes a new, linked row | Full history | Finding the current state may mean following links |
| Keep visits and seats separate | They change independently | More cases to handle |
| Run the chatbot inside the API | One sign-in, one database connection, one set of rules | Chatbot and API are released together |
| Retry AWS calls only for temporary errors | Repeating a wrong request never helps | We keep a list of which errors are temporary |

## Strict or relaxed?

One question decides how each part handles failure: **what does it cost if this goes wrong?**

- **Bookings are strict.** A wrong answer means two people at one desk. If the app is not sure, it stops and says so.
- **Extending a session or refreshing a department is relaxed.** If it fails, the app logs it and carries on, because slightly old data harms nobody and a blocked sign-in does.

## Lessons from building it

1. **Holding a lock proves only that nobody else holds it now.** You must read the data again after you get it.
2. **Check ownership last.** A check at the start can be out of date by the time you commit. The final update must confirm that the request is still yours, and roll back if it is not.
3. **Test races with a real database.** Fake connections cannot show how two transactions behave together. The tests in `backend/tests/integration` run two real ones.
4. **One feature, one sign-in.** The chatbot once had its own tokens and database connections. Moving it into the main app removed both, and a group of bugs with them.
5. **A cache must never decide a booking.** Places, floor plans and amenities change rarely and are good to cache. Whether a seat is free must always come from the database.
