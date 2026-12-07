# VolunteerConnect – Live Shift Planner
## Project report

- **Organization:** Cybernaut (mini project)
- **Author:** _(add your name and register number)_
- **Stack:** Python Django 5.2, PostgreSQL 16, Django Channels (WebSockets), HTML/CSS/JavaScript
- **Final test result:** 273 automated tests passed, 0 failed

---

## 1. Problem statement

Volunteer organizations coordinate people, events, shifts and venues with spreadsheets and messaging apps. That leads to duplicate registrations, volunteers booked in two places at once, shifts that take more people than they have room for, slow or missing updates, and no record of who actually turned up or who changed what.

VolunteerConnect replaces this with one web application in which the rules are enforced by the server and the database, and every change is visible to the right people straight away.

## 2. Objectives

1. Let volunteers find events (in their city or in every city) and register for shifts.
2. Let organizers create events, zones and shifts and see who registered.
3. Let zone leads mark attendance for their own zones.
4. Let administrators manage accounts and review a complete audit history.
5. Make it impossible to double-register, double-book or oversell a shift, even when many people click at the same moment.
6. Show seat counts, registrations, attendance and announcements live.
7. Handle a hard case safely: an organizer reducing capacity below the number of people already registered.

## 3. Scope

**In scope:** all nine functional requirements (FR-01 to FR-09), four roles, the core business rules 6.1 to 6.7, audit history, automated tests, documentation.
**Out of scope:** payments, email/SMS delivery (notifications are stored and shown in the app and pushed live), native mobile apps, multi-language support, volunteer profile photos.

## 4. Requirements

### 4.1 Functional (summary; evidence per item in `REQUIREMENTS_CHECKLIST.md`)

| ID | Requirement | Where it lives |
|---|---|---|
| FR-01 | Sign-up, login, logout, hashed passwords, role-based access | `accounts/` |
| FR-02 | Event management with Draft / Published / Completed / Cancelled | `events/` |
| FR-03 | Shift management with capacity and validation | `shifts/` |
| FR-04 | Volunteer registration with eight server-side checks | `registrations/services.py` |
| FR-05 | Personal schedule | `registrations/views.py`, `schedule.html` |
| FR-06 | Attendance with history | `attendance/` |
| FR-07 | Announcements and stored notifications | `announcements/`, `notifications/` |
| FR-08 | Real-time updates and audit | `realtime/`, `audit/` |
| FR-09 | City discovery, All Events, cross-city registration | `events/selectors.py`, `events/views.py` |

### 4.2 Non-functional

- **Correctness under concurrency:** no oversold seat and no double-booking when requests overlap in time.
- **Security:** server-side authorization for every action, CSRF protection, escaped output, hashed passwords, sign-in lockout, append-only audit log, no secrets in logs.
- **Data safety:** history is never deleted; withdrawals, cancellations and attendance changes are recorded as new facts.
- **Usability:** responsive layout, clear messages, keyboard-visible focus, reduced-motion support.
- **Reproducibility:** one `requirements.txt`, environment-based settings, a demo-data command, a consistency-check command.

## 5. Technology choices

| Choice | Why |
|---|---|
| Django 5.2 | Mature auth, ORM, forms, templates; Channels adds WebSockets on the same code base |
| PostgreSQL | Row-level locks (`SELECT ... FOR UPDATE`), partial unique indexes and check constraints make the concurrency rules enforceable in the database. SQLite cannot lock rows |
| Django Channels + Daphne | WebSockets with Django authentication; same process serves HTTP and WebSocket |
| Django templates, custom CSS, vanilla JS | No framework needed; fast to load; full control of the sky blue / white design |
| pytest + pytest-django | Short readable tests, real threads for concurrency, async tests for WebSockets |

## 6. Architecture

![Architecture](diagrams/architecture.png)

Each app follows the same layers: **models** (data and database constraints) → **services** (business rules, one transaction each) → **views** (thin: permission check, call service, render) → **templates**. Permissions are in `accounts/permissions.py` (`role_required`) and `events/permissions.py` (`can_manage_event`). The database is the single source of truth; live messages only mirror it.

## 7. Database design

![ER diagram](diagrams/er.png)

Key design points:

- **Signup rows are never deleted.** `status` is CONFIRMED, WITHDRAWN or CANCELLED, with timestamps and (for organizer cancellations) a reason. A volunteer who withdrew may register again; that creates a new row, so the history stays.
- **Duplicate prevention in the database:** a partial unique constraint on `(volunteer, shift)` where `status = CONFIRMED`.
- **Check constraints:** event and shift end after start; capacity above zero; a WITHDRAWN row must have `withdrawn_at`; a CANCELLED row must have `cancelled_at`.
- **Unique keys:** city + venue (case-insensitive), zone name per event, email per user.
- **Foreign keys use PROTECT or SET_NULL** so deleting a user or location cannot erase history.
- **Indexes:** event status/start, location/status, `UPPER(city)` for the city filter, notification user/read, audit action and time.
- **Attendance** has one current row per signup and a separate `AttendanceChange` table: every mark or correction adds a history row.
- **AuditLog** is append-only: the model, its queryset and the Django admin all refuse edits and deletes.

## 8. Roles and permissions

| Action | Volunteer | Organizer | Zone Lead | Admin |
|---|:-:|:-:|:-:|:-:|
| Register, withdraw, see own schedule | yes | – | – | – |
| Browse published events, see announcements for events they joined | yes | – | – | – |
| View any event | yes (published) | yes (all) | – | yes |
| Create events | – | yes | – | yes |
| Edit / publish / cancel an event, zones, shifts | – | own events only | – | all |
| See registrations, remove a volunteer with a reason | – | own events only | – | all |
| Resolve an over-capacity shift | – | own events only | – | all |
| Post announcements | – | own events only | – | all |
| Mark attendance | – | – | shifts in own zones | all shifts |
| Manage users and roles, read audit history | – | – | – | yes |

A test walks every URL in the project and checks that anonymous users get nothing and wrong roles get "403 Forbidden".

## 9. Core business rules and how they are enforced

| Rule | Enforcement |
|---|---|
| 6.1 No duplicate registration | Service check **and** partial unique index (a race that slips past the check hits the index and returns the same friendly message) |
| 6.2 Never exceed capacity | Inside one transaction the shift row is locked (`SELECT FOR UPDATE`), confirmed signups are counted, and the new row is inserted only if there is room. Concurrent requests queue on the lock |
| 6.3 No overlapping shifts | Half-open intervals: refuse if `new_start < existing_end AND new_end > existing_start`. The volunteer row is locked first so two simultaneous requests for different shifts cannot both pass |
| 6.4 Withdrawal | Status becomes WITHDRAWN with a timestamp; seat is released; audit entry; allowed until the organizer-set deadline (hours before the shift, optional per-shift override) |
| 6.5 Capacity reduction | See section 10 |
| 6.6 Event cancellation | Event, its shifts and its confirmed signups become CANCELLED; new registration refused; volunteers and zone leads notified; history and attendance kept |
| 6.7 Location independence | City and All Events live only in the session. Nothing in the filter code touches registrations, and tests compare every registration row before and after changing the filter |

**Lock order** (to avoid deadlocks): register = volunteer → shift → insert; withdraw and cancel = shift → signups; event cancel = event → shifts → signups.

![Registration flow](diagrams/registration_flow.png)

## 10. The capacity-reduction challenge

![Capacity reduction](diagrams/capacity_reduction.png)

Example: capacity 20, 18 registered, organizer sets capacity to 15.

1. The change is saved and the shift becomes **OVER_CAPACITY**. Nobody is removed.
2. New registrations are refused with a clear message.
3. Warnings appear on the event page, the registrations page and a dedicated resolve page; watching browsers show a live banner.
4. Only the event's organizer or an administrator can resolve it: raise the capacity, or cancel chosen volunteers with a reason the volunteers can see. Volunteers withdrawing also reduces the count.
5. When the count is back within capacity the shift reopens automatically.
6. The capacity change, the over-capacity flag, every cancellation and the resolution are in the audit history.

Related decision: changing a shift's times is blocked while volunteers are registered, because moving it could silently double-book people and cannot be done safely under concurrency.

![Resolve page](screenshots/cp5-resolve.png)

## 11. Real-time design

![Real-time flow](diagrams/realtime_flow.png)

- One WebSocket per tab at `/ws/live/`. Anonymous and deactivated users are refused at connect.
- Four kinds of group: `user_<id>` (notifications), `watch_<event>` (seat counts and status for anyone allowed to see a published event), `event_<id>` (staff: who registered, attendance), `zone_<id>` (the zone lead).
- **Every subscription is authorized** against fresh database state. Volunteers receive counts, never who registered.
- **Broadcast only after commit** (`transaction.on_commit`), with numbers re-read from the database. A rolled-back change sends nothing.
- **Reconnection:** the client retries with back-off and re-subscribes; each subscribe is answered with a snapshot from the database, so missed messages do not matter. Messages carry ids so repeats are ignored.
- Logging out, deactivation or a role change closes that user's sockets.

## 12. Security summary

| Threat | Defence | Evidence |
|---|---|---|
| Opening admin/organizer URLs by hand | `role_required` + object-level checks on every view | route-scan test for all roles |
| Acting on another person's registration | Lookups filtered by owner; organizer checks `can_manage_event` | IDOR tests |
| Forged requests | CSRF middleware | test with enforced CSRF |
| Script injection | Template auto-escaping | test with `<script>` in five pages |
| Choosing a role at sign-up | Role never read from the request | mass-assignment test |
| Password guessing | 5 failures per username and address → 15 minute lock (HTTP 429) | lockout tests |
| Secrets in logs | Secrets stripped at any depth; password values never reach the audit log | log-scan test |
| Tampering with history | Append-only audit log | model/queryset/admin tests |
| Weak production setup | Refuses to start in production mode with a weak secret key; HTTPS redirect, HSTS, secure cookies | `check --deploy` test |
| Unauthorized live data | Per-subscription authorization; staff topics refused to volunteers | 15-case WebSocket matrix |

## 13. User interface

Sky blue and white theme, Bricolage Grotesque and Figtree fonts, inline SVG icons, hover and press animations on buttons and cards, an animated capacity bar, toasts, a "Live / Reconnecting" indicator and a notification bell with an unread count. On phones, tables become stacked cards so no column or action button is hidden. Animations respect the reduced-motion setting.

| Volunteer: find events | Volunteer: event and shifts |
|---|---|
| ![Browse](screenshots/v-browse-all-d.png) | ![Detail](screenshots/v-detail-d.png) |

| Organizer: event | Zone lead: attendance (phone) |
|---|---|
| ![Organizer](screenshots/o-detail-d.png) | ![Attendance](screenshots/z-attendance-m.png) |

All pages are in `docs/screenshots/`.

## 14. Testing

273 automated tests, all passing (run `python -m pytest -q`).

| Area | Tests |
|---|---|
| Accounts, roles, dashboards | 61 |
| Events, zones, shifts, validation, permissions | 55 |
| Registration rules, withdrawal, capacity reduction, cancellation | 57 |
| Concurrency with real threads (last seat, double click, overlap, withdraw + register) | 5 |
| City discovery, All Events, cross-city, filter independence | 17 |
| Attendance, announcements, notifications | 18 |
| WebSocket authentication, authorization, live updates, reconnection | 15 |
| Security (all-URL scan, audit, lockout, CSRF, XSS, production settings, consistency) | 22 |
| Foundation | 20 |
| Demo data, phone layout markup, mentor scenario | 3 |

Manual checks (headless Chromium): two separate browser sessions for live updates and the capacity challenge; 24 pages at desktop and phone width for layout. Full per-phase results and bugs found are in `TEST_REPORT.md`.

**Bugs found by testing and fixed during development** include: a lock on the event row that could deadlock registrations, audit entries that logged a timezone-only difference as a change, a template variable shadowed by the navigation block, tables that hid action buttons on phones, and a live banner that did not appear on status-only changes.

## 15. Differences from the Phase 1 design

- `AttendanceHistory` became `AttendanceChange`.
- The WebSocket code is its own `realtime` app rather than part of `notifications`.
- Preferred city is kept in the session only (approved decision), so there is no `VolunteerProfile` table.
- Added: `check_consistency` and `seed_demo` commands, sign-in lockout, read-only audit log.

## 16. Policy decisions (all in `TECHNICAL_DECISIONS.md`)

Approved by the owner: PostgreSQL; withdrawal only until an organizer-set deadline; organizers view all events but edit their own; preferred city in the session; attendance editable with history; registration auto-confirmed; re-registration allowed with history kept; over-capacity resolved by the organizer or an admin; maximum 5000 seats per shift.
Provisional (my proposals, accepted for Phases 4–9): shift length 15 min–12 h; event status flow; shift times locked while volunteers are registered; registration closes when a shift starts; zone leads mark only their own zones and only after the shift starts; announcement audience; notification triggers; WebSocket topics; lockout parameters.

## 17. Limitations and future work

- Redis channel layer for several server processes is configured but not tested.
- Lockout counters are per process unless a shared cache is configured.
- No Content-Security-Policy header.
- Not tested on physical phones, other browsers, with screen readers, or under heavy load.
- Notifications are in-app only; email or SMS would be a natural addition.
- Possible extensions: calendar export, waiting lists, volunteer hours reports, organizer co-management of an event.

## 18. How to reproduce

See `README.md`. A clean install (new virtual environment, new database) from the delivered zip was run for this report: `migrate`, `seed_demo`, `check_consistency` and the 273 tests all succeeded.
