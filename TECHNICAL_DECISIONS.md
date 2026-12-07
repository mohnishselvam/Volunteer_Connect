# Technical Decisions

Status: **provisional** until approved. Last updated: 2026-12-02.

## Approved by the project owner (2026-12-02)

| # | Topic | Decision |
|---|---|---|
| D1 | Database | PostgreSQL (needed for row locking in last-seat concurrency). SQLite only as a fallback for quick local runs; the concurrency test requires PostgreSQL. |
| D2 | Withdrawal | Allowed only until a deadline. The **organizer sets the deadline**. |
| D3 | Organizer scope | Organizers can **view all events** (including other organizers'). |
| D4 | Preferred city | Stored in the **session only**. Not saved to the profile. |
| D5 | Attendance | **Editable after marking.** Every change is kept as history. |
| D6 | Registration | **Automatically confirmed.** No organizer approval step. |
| D7 | Theme | **Sky blue and white.** Strong focus on hover animations, icons and polish. |

## Confirmed on 2026-12-02
P1 (organizers view all events, edit only their own), P2 (organizer-set withdrawal cutoff in hours before shift, optional per-shift override), P3 (re-registration allowed, past registrations kept) and P4 (over-capacity resolved by the event's organizer or an admin) are confirmed. P5 and P6 are applied in the Phase 2 build.

## Provisional interpretations (P1–P4 confirmed above)

| # | Topic | Proposed interpretation |
|---|---|---|
| P1 | Organizer edit rights | View all events, but **edit/manage only events they created**. Administrators manage everything. |
| P2 | Withdrawal deadline model | `Event.withdrawal_cutoff_hours` (hours before shift start, default 24), with an optional per-shift override `Shift.withdrawal_cutoff_hours`. After the cutoff, volunteers cannot withdraw; organizers/admins still can, with an audit record. |
| P3 | Duplicate rule vs re-registration | Partial unique constraint on `(volunteer, shift)` where status is `CONFIRMED`. A volunteer who withdrew may register again (a new row), and withdrawn rows are kept as history. |
| P4 | Over-capacity resolution | Shift becomes `OVER_CAPACITY`. Only the event owner or an admin may resolve it, by (a) raising capacity or (b) cancelling selected signups with a reason (volunteers are notified). Volunteer withdrawals also reduce the count. |
| P5 | Frontend stack | Django templates, custom CSS (no Bootstrap), vanilla JavaScript, inline SVG icon sprite. No extra frontend dependencies. |
| P6 | Active registration | A signup is *active* when `status = CONFIRMED`. Only active signups count toward capacity and overlap checks. |

## Phase 4 decisions (provisional, say if you want different values)

| # | Topic | Decision |
|---|---|---|
| P7 | Shift duration and size | A shift lasts 15 minutes to 12 hours, must sit inside its event's start and end, and has 1 to 5000 seats. |
| P8 | Event status flow | Draft → Published → Completed; Published → Draft (unpublish); Draft or Published → Cancelled. Completed and Cancelled are final and cannot be edited. "Completed" can only be set once the event has started. A past event cannot be published or created. |
| P9 | Cancelling an event | All its shifts become Cancelled. Volunteer notifications are added in Phase 7. |
| P10 | Shift open/closed | An organizer can close and reopen registration on a shift. Capacity reduction below existing registrations (rule 6.5) is built in Phase 5 when registrations exist. |
| P11 | Locations | A location is a city plus a venue (unique, ignoring case). Organizers and admins can add locations. |
| P12 | Withdrawal cutoff | 0 to 720 hours before the shift; the shift can override the event's value. Enforced in Phase 5. |
| P13 | Where admins manage events | Administrators use the same event pages as organizers (`/organizer/events/`) but can edit every event. |

## Phase 5 decisions (provisional, say if you want different values)

| # | Topic | Decision |
|---|---|---|
| P14 | Changing shift times | Blocked while volunteers are registered, because moving a shift could double-book people and cannot be done safely under concurrency. Capacity and title can still change. |
| P15 | Registration cutoff | Registration closes when the shift starts. |
| P16 | Event cancellation | Confirmed signups become CANCELLED (reason "Event cancelled"); nothing is deleted. |
| P17 | Capacity | Maximum 5000 seats per shift (raised from 1000 at the owner's request). |

## Phase 6 decisions
| # | Topic | Decision |
|---|---|---|
| P18 | Default view | Until a city or All Events is chosen, the browse page lists nothing and asks for a choice. |
| P19 | City matching | Case-insensitive exact match on the location's city, done in SQL; selector lists cities that have discoverable events. |

## Phase 7 decisions (provisional)
| # | Topic | Decision |
|---|---|---|
| P20 | Who marks attendance | Zone Leads for shifts in their assigned zones, and admins for any shift. Organizers cannot; shifts without a zone can only be marked by an admin. |
| P21 | When | Only for confirmed registrations, and only once the shift has started. Editing later is allowed and every change is kept. A registration with no mark counts as Pending. |
| P22 | Announcement audience | Volunteers with a confirmed registration in the event (or the chosen zone) plus the zone leads concerned. Only published or completed events can have announcements. |
| P23 | Notifications | Stored in the database in the same transaction as the action. Sent for: registration, withdrawal, organizer cancelling a registration, event cancellation, announcements. Shift-time changes need none because they are blocked while volunteers are registered (P14). |

## Phase 8 decisions
| # | Topic | Decision |
|---|---|---|
| P24 | Topics | `watch` (seats and status; every signed-in user for published events, staff and people with a registration otherwise), `event` (owner organizer, admin), `zone` (assigned lead, admin). |
| P25 | Privacy | Who registered or was marked present goes only to staff topics; volunteers get counts. |
| P26 | Reconnect | No message replay. A fresh snapshot from the database on every subscribe. |
| P27 | Session changes | Logout, deactivation or role change closes that user's sockets; the client does not retry after a 4401 refusal. |

## Phase 9 decisions
| # | Topic | Decision |
|---|---|---|
| P28 | Audit log | Append-only; nobody can edit or delete it from the application or the Django admin. |
| P29 | Login protection | 5 failures per username and address, 15 minute lock, counted in the cache. |
| P30 | Production | Debug off means HTTPS redirect, 30-day HSTS (preload opt-in), secure cookies, and a 50+ character secret key is required. |

## Architecture notes
- Custom user model (`accounts.User`) created before the first migration.
- Business rules live in service modules (`registrations/services.py`, etc.), not in views.
- Registration runs in `transaction.atomic()` with `select_for_update()` on the shift row.
- WebSocket broadcasts are sent via `transaction.on_commit`.
- The database is the source of truth; reconnecting clients re-fetch state.
