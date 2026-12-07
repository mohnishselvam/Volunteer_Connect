# Viva questions and answers

Short answers first; the file or test where you can show it follows in brackets.

## Design and data

**1. Why PostgreSQL and not SQLite?**
The last-seat problem needs row-level locks (`SELECT ... FOR UPDATE`) and partial unique indexes. SQLite locks the whole database file and cannot lock a row, so the concurrency guarantee could not be demonstrated. [`registrations/services.py`, `tests/test_concurrency.py`]

**2. Why do you never delete a registration?**
Withdrawals, organizer cancellations and event cancellations must stay visible (rule 6.4, 6.6). A status column plus timestamps keeps history; only CONFIRMED rows count toward capacity and overlaps. A volunteer who withdrew and registers again gets a new row. [`registrations/models.py`]

**3. How do you stop duplicate registrations?**
Two layers: the service checks first and gives a friendly message; a partial unique index on `(volunteer, shift) WHERE status='CONFIRMED'` makes a duplicate impossible even if two requests slip past the check. [`uniq_active_signup_per_volunteer_shift`]

**4. What is "active registration"?**
A signup with status CONFIRMED. Withdrawn and cancelled rows are history and use no seat.

**5. Why is the city stored only in the session?**
It was an approved decision: the city is a browsing preference, not profile data, so changing it can never alter registrations. [`events/views.py::browse`]

## Concurrency and consistency

**6. Two people click Register for the last seat at the same moment. What happens?**
Both requests start a transaction and ask for a lock on the shift row. One gets it, counts the seats, inserts, commits. The other waits, then counts again, sees the shift is full and is refused. Test: 10 threads race for 1 seat, exactly 1 wins; 12 for 3, exactly 3. [`test_concurrency.py`]

**7. How do you prevent one volunteer being booked into two overlapping shifts at once?**
The volunteer's own row is locked first, so two simultaneous requests for different shifts by the same person are serialised; the overlap query then sees the first registration. Overlap rule: `new_start < existing_end AND new_end > existing_start` (half-open, so 09:00–11:00 and 11:00–13:00 are allowed).

**8. How do you avoid deadlocks?**
A fixed lock order everywhere: volunteer → shift → signup rows; event → shifts → signups. An early bug (also locking the event row) was found and fixed by restricting the lock to the shift (`of=("self",)`).

**9. What does `check_consistency` do?**
Reads the database directly and reports oversold shifts, wrong over-capacity flags, duplicate or overlapping confirmed signups, confirmed signups on cancelled events, and missing timestamps. A test corrupts data on purpose to prove it detects problems.

## Mentor challenge

**10. Capacity 20, 18 registered, organizer sets 15. What happens?**
Everyone is kept, the shift becomes OVER_CAPACITY, new sign-ups are refused, warnings are shown (and pushed live), and only the event's organizer or an admin can resolve it: raise capacity or cancel chosen volunteers with a reason. Withdrawals also help. When the count is within capacity the shift reopens. Everything is audited.

**11. Why can't the organizer change shift times once volunteers are registered?**
Moving a shift could silently double-book people and cannot be made concurrency-safe without re-validating every registration. Capacity and title can still change. (Decision P14.)

## Security

**12. How do you stop a volunteer opening `/manage/users/` by typing the URL?**
Every view uses `role_required(...)`, which checks the server-side role; the wrong role gets 403 and anonymous users are sent to login. A test walks every URL in the project for every role. [`tests/test_security.py`]

**13. How is an organizer stopped from editing someone else's event?**
`can_manage_event(user, event)`: owner organizer or admin. Organizers may *view* all events (approved decision) but every edit, status change, shift, zone, registration and announcement endpoint calls this check.

**14. Which web attacks did you consider?**
CSRF (middleware, tested with enforced CSRF), XSS (auto-escaping, tested with script tags on five pages), IDOR (lookups filtered by owner), mass assignment (role never read from sign-up form), brute force (lockout after 5 failures), SQL injection (ORM only; tested with hostile city text).

**15. What is in the audit log, and what is not?**
Actor, action, object type and id, old and new values (only changed fields, times in UTC), outcome, timestamp. Passwords, hashes and session ids are stripped at any depth, and tests scan the log after sign-up, login, failed login and user creation. The log is append-only: save, delete and bulk update raise errors, and the Django admin is read-only for it.

**16. What happens in production mode?**
With `DJANGO_DEBUG=false` the app refuses to start without a 50+ character secret key and turns on HTTPS redirect, HSTS, secure cookies, no-sniff and frame denial; `check --deploy` passes with no warnings (tested).

## Real time

**17. How do you know a live update is true?**
Broadcasts are queued with `transaction.on_commit` and the numbers are re-read from the database after the commit. A rolled-back change sends nothing (tested). The database is the source of truth; the socket only mirrors it.

**18. How are WebSockets authenticated and authorized?**
The session cookie authenticates the connection; anonymous and deactivated users are refused. Every subscribe is checked against fresh database state: `watch` (published events, anyone signed in), `event` (owner organizer or admin), `zone` (assigned lead or admin). Volunteers receive counts but never who registered. [`realtime/authorize.py`, `test_realtime.py`]

**19. What if the connection drops?**
The client reconnects with back-off, re-subscribes, and the server answers with a snapshot from the database, so nothing depends on replaying missed messages. Each push has an id and repeats are ignored. Logout, deactivation or a role change closes the user's sockets.

**20. Is polling used?**
No. Pages are updated by WebSocket messages. Page refreshes are only suggested (a "Refresh" banner) when a page's buttons would be out of date.

## Process and testing

**21. How many tests, and what do they cover?**
273, all passing: rules, permissions, discovery, concurrency with real threads, WebSocket behaviour, security. They check database state, not just status codes. [`TEST_REPORT.md`]

**22. Name a bug testing found.**
The audit log recorded a timezone-only difference as a change; locking the event row could deadlock; a template variable named `current` was overwritten by the navigation block (twice); tables hid action buttons on phones; the live banner missed status-only changes.

**23. What are the limitations?**
Redis (multi-process live updates) untested; lockout counter per process; no Content-Security-Policy; not tested on physical devices or with screen readers; notifications are in-app only.

**24. Which decisions were yours and which the owner's?**
Approved by the owner: PostgreSQL, organizer-set withdrawal deadline, organizers view all but edit own, city in session, attendance editable, auto-confirmed registration, re-registration with history, over-capacity resolved by organizer/admin, 5000 seats maximum, the sky blue and white theme. The rest are listed as provisional in `TECHNICAL_DECISIONS.md` (P7–P30) and were accepted phase by phase.

**25. What would you add next?**
Email/SMS delivery of notifications, waiting lists, calendar export, volunteer hours reports, and a Redis-backed deployment with load testing.
