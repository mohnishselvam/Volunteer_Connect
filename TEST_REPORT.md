# Test Report

## Phase 2 – Foundation (2026-12-02)

Command: `python -m pytest -q` against PostgreSQL 16.
Result: **20 passed, 0 failed.**

| Area | Tests | What is verified |
|---|---|---|
| Custom user model | 4 + 4 role cases | configured as `accounts.User`; default role is Volunteer; password is hashed; superuser becomes Administrator; email is unique; role helpers are mutually exclusive |
| Database | 1 | connection vendor is PostgreSQL |
| Landing page | 2 | theme and script are linked; 36 sample seats rendered; seat counts match their labels |
| App shell navigation | 5 | sidebar items differ per role; anonymous users see none |
| Static and theme | 2 | assets exist; sky blue / white tokens and reduced-motion rule present |
| Settings and ASGI | 2 | cookie flags; ASGI routes HTTP and WebSocket |

Also run: `python manage.py check` (no issues) and `python manage.py migrate` (applied cleanly).
Manual check: landing page screenshots reviewed at desktop and mobile widths.

## Phase 3 – Authentication and permissions (2026-12-02)

Command: `python -m pytest -q` against PostgreSQL 16. Result: **81 passed, 0 failed** (20 from Phase 2, 61 new).

| Area | What is verified |
|---|---|
| Registration | creates a Volunteer with hashed password and logs in; posted role/staff/superuser values are ignored; password mismatch and weak passwords create nothing; duplicate email rejected ignoring case; email stored lowercase |
| Login / logout | each role lands on its own dashboard; wrong password gives an error and no session; deactivated user cannot log in and an existing session ends; external `next` URL ignored; logout needs POST and ends the session |
| Protected pages | anonymous users redirected to login with `next` (7 URLs); every role-restricted page opened with every role: only the matching role gets 200, others 403 (24 combinations); volunteer typing an admin URL gets the 403 page |
| Privilege escalation | an organizer or volunteer posting a role change to the admin endpoint gets 403 and the role stays unchanged; CSRF is enforced |
| Admin management | role change saved and audited with old and new values; admin cannot demote or deactivate themselves; deactivated user cannot log in; invalid role rejected; created user has hashed password and no password in the audit entry; search and role filter query the database; dashboard numbers equal database counts |
| Audit | `record()` strips password fields |

Manual check: login, register, admin dashboard, users list and mobile volunteer dashboard reviewed in screenshots. A bug found this way (a template variable hiding the paginator on the Users page) was caught by the tests and fixed. The count-up number animation had a race that could leave 0 on screen; fixed and re-checked visually.

## Phase 4 – Events and shifts (2026-12-03)

Command: `python -m pytest -q` against PostgreSQL 16. Result: **136 passed, 0 failed** (81 earlier, 55 new).

| Area | What is verified |
|---|---|
| Database constraints | event and shift reject end-before-start; shift rejects zero capacity; city+venue unique ignoring case; zone name unique per event only; locations and events cannot be deleted while history depends on them |
| Validation | shift length limits (too short, too long), outside the event window (early and late), capacity 0 and 5001, exact limits accepted, zone from another event, zone lead role, shrinking an event around shifts, withdrawal deadline limit, cutoff fallback (0 treated as a real value) |
| Permissions | volunteers and zone leads get 403 on organizer pages; an organizer can view but not edit, publish, cancel or add shifts and zones to another organizer's event, nor edit their existing shifts and zones (database unchanged); admin manages all; deactivated organizer loses rights |
| Event creation | owner and status come from the server, not the form; past start and backwards times rejected; audit entry written |
| Status rules | full publish, unpublish, complete flow with audit; 7 illegal transitions refused with no change and no audit entry; ended events cannot be published; future events cannot be completed; cancelling cancels shifts and deletes nothing; status endpoint is POST only |
| Shifts and zones | create with audit; invalid values rejected by the server; edit records old and new capacity; close and reopen; cancelled and over-capacity shifts cannot be reopened; frozen events refuse changes; duplicate zone names refused |
| Locations | trimmed, duplicates refused, volunteers forbidden, external redirect ignored |
| Dashboards | organizer and admin numbers equal database counts and exclude other organizers' events |

Bugs found by testing and fixed: audit compared times as text so a timezone difference looked like a change (now stored in UTC).
Manual check: events list, event detail (own and another organizer's), organizer dashboard, create form and mobile detail reviewed in screenshots; four small layout fixes made.

## Phase 5 – Volunteer registration (2026-12-05)

Command: `.venv/bin/python -m pytest -q` against PostgreSQL 16. Result: **198 passed, 0 failed** (136 earlier, 62 new).

| Area | What is verified |
|---|---|
| Registration rules | success, duplicate, full, closed, started, cancelled event, draft event, wrong role, inactive user; all refusals leave the database unchanged |
| Overlap | overlapping refused, adjacent (end = start) allowed, cancelled/withdrawn shifts ignored |
| Withdrawal | deadline enforced, seat released, history kept, re-registration creates a new row, audit entries |
| Capacity reduction (6.5) | 20 to 15 with 18 registered: nobody removed, OVER_CAPACITY, new sign-ups refused, warnings shown, audit written, auto-resolves on withdrawals or higher capacity; resolve page needs reason and selection; only owner or admin |
| Event cancellation (6.6) | shifts and signups cancelled, rows kept, registration refused |
| Concurrency (real threads) | 10 for 1 seat: exactly 1 wins; 12 for 3: exactly 3; double click: 1 row; overlapping shifts: 1 win, no deadlocks; withdraw + register mix never exceeds capacity |
| Pages | browse, public detail, schedule, dashboard numbers equal database counts |

Bugs found and fixed: a lock on the event row could deadlock (now locks only the shift row); four test mistakes (missing import, HTML-escaped apostrophe in assertion, sloppy assertion removed).

## Phase 6 – Location discovery (2026-12-05)

Result: **215 passed, 0 failed** (198 earlier, 17 new in `tests/test_discovery.py`).

| Area | What is verified |
|---|---|
| City mode | only that city's events; case and spaces ignored; unknown city gives an empty state; injection-style text is harmless |
| All Events | every city shown with city and venue; toggle off returns to the remembered city |
| Session | choice remembered per session, not saved to the profile, new browser starts empty |
| Hidden events | drafts, cancelled and finished events never appear in any mode; drafts cannot be opened by URL |
| Cross-city | registering outside the selected city works; capacity, duplicate and overlap rules still apply |
| Independence | changing city or toggle leaves every registration row identical; schedule shows all cities; withdrawal still works while filtered elsewhere |

## Phase 7 – Attendance, announcements, notifications (2026-12-05)

Result: **233 passed, 0 failed** (215 earlier, 18 new in `tests/test_phase7.py`).

| Area | What is verified |
|---|---|
| Attendance | mark and edit with history kept; unchanged value adds no history; admin can mark any shift; zone lead only own zones, never zone-less shifts; organizer, volunteer and other leads get 403 with no change; refused before shift start, for withdrawn registrations and for invalid status; audit entries |
| Announcements | event-wide and zone-only recipients; outsiders not notified; only owner organizer or admin can create; blank, draft-event and cross-zone refused; each role sees only relevant announcements |
| Notifications | registration, withdrawal, cancellation, event cancellation create the right rows; a refused registration creates none; users see and mark only their own; unread count in navigation; mark-all-read; GET on mark-read refused |

Bug found and fixed: a template variable named `current` was shadowed by the navigation's `with` block (same cause as Phase 3), so the inbox used `notes`.
Not checked visually yet: the new pages (attendance, announcements, inbox).

## Phase 8 – Real-time (2026-12-06)

Result: **248 passed, 0 failed** (233 earlier, 15 new in `tests/test_realtime.py`, running real consumers with the in-memory channel layer).

| Area | What is verified |
|---|---|
| Authentication | anonymous and deactivated users refused; signed-in user gets a snapshot |
| Authorization | 15 role/topic cases (draft hidden, staff topics denied to volunteers, other organizer and other zone lead denied, admin allowed, unknown object); malformed requests get an error |
| Privacy | volunteers receive seat counts but never who registered |
| Live updates | registration, withdrawal, capacity change, attendance, announcement, event cancellation, notification to owner only; every push carries an id |
| Consistency | nothing is sent when the transaction rolls back |
| Reconnection | a reconnecting client gets the current database state in the snapshot |
| Sessions | deactivation, role change and logout close open sockets; a user deactivated without a signal cannot subscribe |

Manual two-browser check (organizer and volunteer, throwaway database): both showed Live; the volunteer's registration updated the organizer's seat count 0 to 1 with a toast and no reload. The first attempt used a bare ASGI server that does not serve static files, so the check was repeated with `runserver`.
Not tested: Redis channel layer, many simultaneous sockets, an expired session on an already open socket (the socket stays until logout, deactivation or reconnect).

## Phase 9 – Audit and security (2026-12-06)

Result: **270 passed, 0 failed** (248 earlier, 22 new in `tests/test_security.py`).

| Area | What is verified |
|---|---|
| Endpoint authorization | all routes scanned: anonymous never gets a page or action; wrong roles get 403 on admin, organizer, zone, volunteer and attendance prefixes; no 500 for any role or method |
| Audit history | admin only; filters (outcome, action, text, dates, bad dates); records cannot be saved over, deleted or bulk-updated; read-only in Django admin |
| Sensitive data | nested secrets stripped; registration, login, failed login and admin user creation leave no password, hash or session id in the log |
| Sign-in | lockout after 5 failures (even with the right password), per-username, reset on success, sign-in/out audited |
| Web attacks | CSRF enforced; script tags escaped on 5 pages; IDOR on withdraw and cancel refused; role cannot be chosen at sign-up |
| Consistency | clean data passes; deliberately corrupted data (oversold seat, double-booking) is reported with exit code 1 |
| Production | weak secret key refuses to start; `check --deploy --fail-level WARNING` passes |

Manual check: audit history page reviewed in a screenshot.
Not covered: Content-Security-Policy, shared-cache lockout across processes, penetration testing.

## Phase 10 – Testing and UI polish (2026-12-06)

Result: **273 passed, 0 failed** (270 earlier, 3 new in `tests/test_polish.py`). Concurrency and real-time tests repeated 3 times: 20 passed each time.

| Area | What is verified |
|---|---|
| Demo data | `seed_demo` builds consistent data (passes `check_consistency`), has the 18-of-20 shift, refuses a second run |
| Responsive markup | every table in every template is marked for the phone layout and every cell has a label |
| Mentor scenario | capacity 20 to 15 via the web form: redirect to resolve page, status OVER_CAPACITY, 18 kept, new sign-up refused, organizer cancels 3 with a reason, shift reopens, audit entries, consistency check clean |

Manual checks (headless Chromium, demo data): 24 pages x 2 widths; no sideways scroll, no unlabelled fields, no console errors; table layout, badge wrapping, toast button and live banner bugs found and fixed; CP-5 run with an organizer and a volunteer in separate browsers. The first screenshot run showed old markup because the demo server cached templates; it was restarted and the check repeated.
Not tested: real phones and other browsers, screen readers, colour-contrast tooling, load.

## Final summary (2026-12-07)

273 passed, 0 failed (run time about 18 s). A clean install from the delivered zip (new virtual environment, new PostgreSQL database) ran `migrate`, `seed_demo`, `check_consistency` and the full suite successfully. Test counts by file: accounts 61, events and shifts 55, registration 57, concurrency 5, discovery 17, attendance/announcements/notifications 18, real time 15, security 22, foundation 20, polish 3.

## Known gaps
- Cross-city registration and filter independence tests arrive with Phase 6.
- JavaScript (count-up, toasts, menu) has no automated tests; checked visually only.
- Fonts load from Google Fonts; the sandbox could not reach them, so screenshots used fallback fonts.
- Hover and seat-fill animations were not exercised automatically; they need a visual check in your browser (hover effects were not covered by the screenshots either).
- `check --deploy` reports one warning (expected in development; to be reviewed in Phase 9).
