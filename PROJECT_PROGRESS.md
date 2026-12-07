# Project Progress

| Phase | Status | Notes |
|---|---|---|
| 0 – Workspace inspection | Done | Workspace was empty (greenfield). |
| 1 – Requirements and architecture | Approved | See `docs/PHASE1_ARCHITECTURE.md`; P1–P4 confirmed. |
| 2 – Django foundation | Done, awaiting approval | Custom user, PostgreSQL, env config, 9 apps, ASGI, theme, base templates. 20 tests pass. |
| 3 – Authentication and permissions | Done, awaiting approval | Register, login, logout, role-based access, four dashboards, admin user and role management, minimal audit log. 81 tests pass. |
| 4 – Events and shifts | Done, awaiting approval | Locations, events, zones, shifts, organizer workflows, DB constraints, audit. 136 tests pass. |
| 5 – Volunteer registration | Done, awaiting approval | Discovery, registration, duplicate/capacity/overlap rules, withdrawal deadline, schedule, capacity reduction (6.5), event cancellation (6.6), concurrency tests. 198 tests pass. |
| 6 – Location discovery | Done, awaiting approval | City selector, All Events toggle, database filtering, city index, cross-city registration, filter independence. 215 tests pass. |
| 7 – Attendance and announcements | Done, awaiting approval | Attendance with history, announcements, persistent notifications. 233 tests pass. |
| 8 – Real-time | Done, awaiting approval | WebSocket with auth and per-topic authorization, after-commit broadcasts, snapshots on reconnect, live client. 248 tests pass; two-browser check done. |
| 9 – Audit and security | Done, awaiting approval | Audit history page, append-only log, sign-in auditing and lockout, endpoint authorization scan, production settings, consistency command. 270 tests pass. |
| 10 – Testing and UI polish | Done, awaiting approval | Demo data command, 24 pages checked at desktop and phone width, phone table layout fixed, live banner fix, mentor scenario run in two browsers. 273 tests pass. |
| 11 – Documentation and submission | Done, awaiting approval | README, report (+PDF), requirements checklist, demo guide, viva Q&A, diagrams, screenshots; clean-install check passed. |

## Phase 11 detail
Delivered:
- `README.md` rewritten (quick start, demo accounts, configuration, layout, limitations).
- `docs/PROJECT_REPORT.md` and `.pdf` (problem, requirements, architecture, ER, roles, rules and enforcement, capacity challenge, real time, security, UI, testing, differences from the Phase 1 design, limitations).
- `docs/REQUIREMENTS_CHECKLIST.md`: the 27 acceptance items, FR-01 to FR-09, rules 6.1 to 6.7 and CP-1 to CP-6, each with evidence. One item is marked "Partly" (responsive UI: not tested on physical devices).
- `docs/DEMO_GUIDE.md`, `docs/VIVA_QA.md`, six diagrams (PNG + Mermaid source) and 28 screenshots.
- Clean-install check: new virtual environment and new database from the delivered zip; `migrate`, `seed_demo`, `check_consistency` and 273 tests all passed.
Not done: running the demo on another person's machine, a rehearsed viva.

## Phase 10 detail
Done and checked:
- `python manage.py seed_demo` creates 1 admin, 2 organizers, 2 zone leads, 20 volunteers, 4 cities, 6 published events, 1 draft, an event running now (for attendance) and a shift with 18 of 20 seats taken (for the capacity demo). Refuses to run twice. Passwords default to `Demo-pass-123`.
- Screenshot review of 24 pages at 1280 px and 390 px for every role, with automatic checks for sideways scrolling, unlabelled form fields and browser console errors: none found after the fixes below.
- Fixed: on phones, tables hid columns and action buttons off-screen (attendance buttons, remove-volunteer forms, shift actions). Every table now turns into stacked cards under 720 px. Fixed: "You're registered" badge wrapping; toast close button too small; live "Refresh" banner did not appear when only a shift's status changed.
- Mentor scenario (CP-5) run in two real browsers: organizer cuts 20 seats to 15 with 18 registered, lands on the resolve page with the warning, the volunteer's page shows the live "Refresh" banner and the shift as unavailable, nobody removed. Same flow is an automated test.
- Regression: full suite 273 passed; concurrency and real-time tests run 3 times in a row with no flakiness.
Not done: automated visual tests, real phone hardware, screen-reader testing, load testing.

## Phase 9 detail
Implemented and tested:
- Audit history page for admins (`/manage/audit/`): filters by person, action prefix, object type, outcome and dates (database queries), paging, before/after values. The audit log is append-only: edits and deletes raise errors (model, queryset and Django admin all read-only).
- Secrets are stripped from audit values at any depth. Sign-in, sign-out, failed sign-in (username only) and blocked sign-in are audited.
- Login lockout: 5 wrong passwords for one username from one address block that username for 15 minutes (HTTP 429), a successful login resets the count.
- Authorization scan: a test walks every route in the project, anonymous users get no page and no action, and each role-restricted prefix (`/manage/`, `/organizer/`, `/zone/`, `/volunteer/`, `/attendance/`) returns 403 to other roles, with no server errors for any role.
- Also tested: CSRF enforced, user text escaped (XSS), a volunteer cannot touch someone else's registration, public sign-up cannot choose a role.
- `python manage.py check_consistency` verifies capacity, duplicate, overlap, cancelled-event and timestamp invariants straight from the database and exits non-zero on a problem (a test corrupts data on purpose and it is detected).
- Production mode (`DJANGO_DEBUG=false`): refuses to start with a weak secret key; HTTPS redirect, HSTS, secure cookies, no-sniff, frame denial; `check --deploy` reports no warnings (tested in a subprocess).
Known limits: no Content-Security-Policy (pages use a few inline handlers); lockout counters are per process unless a shared cache is configured; Redis not tested.

## Phase 8 detail
Implemented and tested:
- `realtime` app: one WebSocket at `/ws/live/` (`LiveConsumer`). Anonymous or deactivated users are refused (code 4401). Groups: `user_<id>`, `watch_<event>` (seat counts and status, any signed-in user for published events), `event_<id>` (owner organizer or admin), `zone_<id>` (assigned zone lead or admin). Every subscribe is authorized against fresh database state.
- Broadcasts use `transaction.on_commit` and read numbers from the database after the commit; a rolled-back change sends nothing. Model signals cover every write path for seats; explicit calls cover event status, attendance, announcements, notifications and event cancellation.
- Reconnection: every (re)subscribe is answered with a snapshot from the database, and the client reconnects with back-off. Each push has an id and the client ignores repeats.
- Logout, deactivation or a role change closes that user's open sockets.
- Live client in `ui.js`: seat counts and capacity bars update in place, a bell counter, toasts, a "Refresh" banner where a page needs it, and a Live / Reconnecting indicator.
- Two-browser check (organizer and volunteer, real servers): the volunteer registered and the organizer's page updated from 0 to 1 seats with a toast, without reloading.
Known limits: in-memory channel layer is single-process (set `REDIS_URL` for several processes; not tested here). Pages needing a full re-render (for example the Register button turning into Full) show a Refresh banner.

## Phase 7 detail
Implemented and tested:
- Attendance: `Attendance` (current status) plus `AttendanceChange` (every mark or edit kept). Present, Absent or Pending; editable; records who and when; only on confirmed registrations and only once the shift has started. Zone Leads mark shifts in their own zones; admins mark any shift. Pages: Zone Lead "My zones" list, per-shift attendance page, real Zone Lead dashboard numbers. Audited.
- Announcements: organizers (own events) and admins publish for the whole event or one zone; volunteers with a registration and the relevant zone leads are notified. Each role sees only relevant announcements (database-filtered).
- Notifications: stored per user for registration, withdrawal, organizer cancellation, event cancellation and announcements, written in the same transaction as the change. Inbox page, mark one or all as read, unread count on the bell.
Not implemented: live delivery of notifications (Phase 8); organizers cannot mark attendance (by design, decision P20).

## Phase 6 detail
Implemented and tested:
- `discoverable_events(city)` filters in the database (case-insensitive city match, functional index `UPPER(city)`); `discoverable_cities()` feeds the selector with cities that have events.
- Browse page: city selector, All Events switch (applies on change, button works without JavaScript), a plain-words status line, city and venue on every card, empty states.
- Preference is stored in the session only (not on the profile). Nothing is listed until a city or All Events is chosen.
- Filters never touch registrations: cross-city sign-ups use the same rules as any other, and My Schedule always shows every city.
Not checked: screenshots of the new filter bar (to do in the Phase 10 polish pass).

## Phase 5 detail
Implemented and tested:
- `Signup` model with a partial unique constraint (one CONFIRMED row per volunteer and shift); rows are never deleted, so withdrawals, cancellations and re-registrations keep history.
- `registrations/services.py`: register, withdraw, cancel, all in one transaction with row locks (volunteer, then shift). Checks: event published and not ended, shift open, not started, not full, not already registered, no overlap (half-open intervals; adjacent shifts allowed).
- Capacity up to 5000 seats. Reducing capacity below registrations marks the shift OVER_CAPACITY, keeps everyone, blocks new sign-ups, shows warnings and offers a resolution page for the event's organizer or an admin (cancel chosen volunteers with a reason). Withdrawals or raising capacity bring it back automatically. All audited.
- Event cancellation also cancels every confirmed signup (reason "Event cancelled", history kept).
- Pages: browse events, public event detail with register/withdraw, My Schedule, organizer registrations page, resolve page, live volunteer dashboard numbers.
- Concurrency tests with real threads: 10 racers for 1 seat, 12 for 3, double-click, overlapping shifts, withdraw plus register.
Not implemented: city filter and All Events toggle (Phase 6), notifications (Phase 7), live updates (Phase 8).

## Phase 4 detail
Implemented and tested:
- Models: `Location`, `Event`, `Zone`, `Shift`. Database-level constraints: event and shift end after start, capacity above zero, unique city+venue (ignoring case), unique zone name per event. Indexes on status/start date and location/status. Foreign keys use PROTECT or SET_NULL so history is never removed by cascade.
- Validation (server side): shifts last 15 minutes to 12 hours, sit inside the event window, have 1 to 5000 seats and use a zone of the same event; zone leads must be active Zone Lead users; an event cannot be shrunk around its shifts; new events must start in the future; withdrawal deadline 0 to 720 hours (event value, optional per-shift override stored; enforced in Phase 5).
- Status flow in `events/services.py` (publish, unpublish, complete, cancel) with row locking and audit. Cancelling an event cancels its shifts and keeps all records.
- Permissions: organizers see every event but manage only their own (`events/permissions.py`); admins manage all; every event, zone and shift endpoint checks this on the server. Completed and cancelled events are frozen.
- Pages: events list (search, status filter, "my events"), event detail with zones and shifts, event, zone, shift and location forms, close/reopen registration on a shift. Organizer and admin dashboards now show database numbers.
- Audit entries for every create, update (changed fields only, times stored in UTC), status change and location creation. A bug found by the tests (the same moment logged as a change because of timezone) was fixed.
Partially implemented: the shift capacity-reduction rule (6.5), seat counts and the over-capacity state are built in Phase 5 with registrations. The `OVER_CAPACITY` status exists but nothing sets it yet. Volunteer notification on cancellation arrives in Phase 7.
Not implemented: event discovery for volunteers (Phase 6), registrations, attendance.

## Phase 3 detail
Implemented and tested:
- Registration always creates a Volunteer; role, staff and superuser flags in the request are ignored. Emails are unique ignoring case.
- Login (inactive accounts refused, external `next` URLs ignored), logout (POST only), session ends when an account is deactivated.
- `role_required` decorator: anonymous users go to login with `next`, wrong role gets a 403 page. Every role page is tested against every role.
- Four role dashboards. The admin dashboard numbers come from database queries; the other three show empty states until their features exist (no invented numbers).
- Admin: user list with search and role filter, create user, edit user, assign role, activate or deactivate. An admin cannot change their own role or deactivate themselves. CSRF is enforced.
- `AuditLog` model and `audit.services.record()` (added early so role changes are recorded; password fields are stripped). Role changes, user creation and registrations are logged.
Partially implemented: audit history screen and filtering (Phase 9); notification bell is a placeholder.
Object-level authorization (a user acting on a specific event, zone or shift) begins in Phase 4, when those objects exist.

## Phase 2 detail
Implemented and tested: custom `accounts.User` with four roles; PostgreSQL configuration from environment variables; in-memory or Redis channel layer; Daphne/ASGI entry point (no WebSocket routes yet); sky blue and white theme (`static/css/theme.css`), UI helpers (`static/js/ui.js`), SVG icon sprite, base and signed-in layouts, landing page.
Partially implemented: signed-in sidebar links are placeholders ("#") until each feature exists.
Not implemented after Phase 2 (done in Phase 3): login, registration, logout, dashboards.
Not yet created: `VolunteerProfile` (contact details only; preferred city stays in the session per D4).
