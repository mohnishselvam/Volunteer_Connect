# Phase 1 – Requirements and Architecture

Status: original design (Phase 1). The as-built design, including the changes made since, is in `PROJECT_REPORT.md` (section 15 lists the differences). Decisions D1–D7 and provisional P1–P6 are in `TECHNICAL_DECISIONS.md`.

## 1. Requirement traceability matrix

| Req | Summary | App(s) | Key models / services | Planned tests |
|---|---|---|---|---|
| FR-01 | Auth and roles | accounts | `User(role)`, role mixins/decorators | register, login/logout, role access |
| FR-02 | Event management | events, locations | `Event`, `Location`, publish/cancel service | create, publish, organizer permissions |
| FR-03 | Shift management | shifts | `Shift`, `Zone`, validation | shift create, time/capacity validation |
| FR-04 | Registration | registrations | `Signup`, `register_for_shift()` | duplicate, capacity, overlap, adjacent |
| FR-05 | Personal schedule | registrations | schedule query | schedule content |
| FR-06 | Attendance | attendance | `Attendance`, `AttendanceHistory` | mark, edit, unauthorized |
| FR-07 | Announcements / notifications | announcements, notifications | `Announcement`, `Notification` | announcement permissions |
| FR-08 | Real-time and audit | audit, notifications (consumers) | `AuditLog`, Channels consumers | WS auth/authz, reconnect, audit |
| FR-09 | City discovery | locations, events | ORM city filter, session city | city, All Events, cross-city, independence |
| Rules 6.1–6.7 | Core business rules | registrations, shifts, events | DB constraints + services | concurrency, withdrawal, capacity reduction, cancellation |
| D2 | Withdrawal deadline | events, registrations | `withdrawal_cutoff_hours` | withdraw before/after cutoff |

## 2. System architecture

```text
Browser (Django templates + CSS + vanilla JS)
   |  HTTP (forms, pages)            |  WebSocket (live updates)
   v                                 v
Daphne (ASGI)
   |-- Django views -> services -> ORM -> PostgreSQL (source of truth)
   |        |
   |        +-- transaction.on_commit -> channel layer group_send
   |
   +-- Channels consumers (auth + authorization on connect/subscribe)
            ^
            +-- Channel layer: in-memory (dev) / Redis (multi-process)
```

Layering inside each app: `models.py` -> `services.py` (business rules, transactions) -> `views.py` (thin) -> `templates/`. Permissions live in `accounts/permissions.py`.

## 3. ER diagram

```mermaid
erDiagram
    User ||--o| VolunteerProfile : has
    User ||--o{ Event : organizes
    Location ||--o{ Event : hosts
    Event ||--o{ Zone : has
    Event ||--o{ Shift : has
    Zone ||--o{ Shift : groups
    User ||--o{ Zone : leads
    User ||--o{ Signup : volunteers
    Shift ||--o{ Signup : receives
    Signup ||--o{ Attendance : tracked_by
    Attendance ||--o{ AttendanceHistory : records
    Event ||--o{ Announcement : has
    Zone ||--o{ Announcement : targets
    User ||--o{ Announcement : authors
    User ||--o{ Notification : receives
    User ||--o{ AuditLog : acts
```

Key fields and constraints:

- **User**: `role` in {VOLUNTEER, ORGANIZER, ZONE_LEAD, ADMIN}, `is_active`.
- **Location**: `city`, `state`, `country`, `venue`, `address`; index on `city`.
- **Event**: `location` FK (PROTECT), `organizer` FK (PROTECT), `start/end_datetime`, `status` {DRAFT, PUBLISHED, COMPLETED, CANCELLED}, `withdrawal_cutoff_hours` (default 24); indexes on `(status, start_datetime)` and `location`; check `end > start`.
- **Zone**: `event` FK, `assigned_zone_lead` FK (SET_NULL).
- **Shift**: `event`, `zone` (nullable), `start/end_datetime`, `capacity` (check > 0), `status` {OPEN, CLOSED, OVER_CAPACITY, CANCELLED}, optional `withdrawal_cutoff_hours`; check `end > start`.
- **Signup**: `volunteer`, `shift`, `status` {CONFIRMED, WITHDRAWN, CANCELLED}, `registered_at`, `withdrawn_at`; partial unique on `(volunteer, shift)` where `status = CONFIRMED`.
- **Attendance**: one per signup, `status` {PENDING, PRESENT, ABSENT}, `marked_by`, `marked_at`. **AttendanceHistory** keeps every change (D5).
- **Notification**: `user`, `kind`, `message`, `read_at`, `created_at`.
- **AuditLog**: `actor`, `action`, `object_type`, `object_id`, `old_values`, `new_values` (JSON, no secrets), `outcome`, `timestamp`; never cascade-deleted.
- Deletion policy: PROTECT/SET_NULL on history-bearing relations; no cascade that would remove signups or attendance.

## 4. Role-permission matrix

| Action | Volunteer | Organizer | Zone Lead | Admin |
|---|:-:|:-:|:-:|:-:|
| Register / log in | ✔ | ✔ | ✔ | ✔ |
| Browse published events (city / All Events) | ✔ | ✔ | ✔ | ✔ |
| View all events (incl. drafts of others) | – | view (P1) | – | ✔ |
| Create events | – | ✔ | – | ✔ |
| Edit / publish / cancel event | – | own only | – | all |
| Manage zones and shifts | – | own events | – | all |
| Change shift capacity / resolve over-capacity | – | own events | – | all |
| Register / withdraw (before cutoff) | ✔ own | – | – | – |
| Cancel someone's signup | – | own events | – | all |
| View volunteers of a shift | – | own events | assigned zones | all |
| Mark / edit attendance | – | – | assigned zones | all |
| Create announcements | – | own events | assigned zone | all |
| Manage users and roles | – | – | – | ✔ |
| Audit history and settings | – | – | – | ✔ |

Every rule is enforced in the backend (role check plus object-level check); hidden buttons are not security.

## 5. URL structure

```text
/                                landing
/accounts/register/  login/  logout/  profile/
/dashboard/                      redirects by role
/events/                         discovery (?city=Salem | ?all=1; city also saved in session)
/events/<id>/                    details + shifts
/schedule/                       my schedule
/shifts/<id>/register/  (POST)   /signups/<id>/withdraw/ (POST)
/notifications/                  /announcements/
/organizer/                      dashboard
/organizer/events/new/  <id>/edit/  <id>/publish/  <id>/cancel/
/organizer/events/<id>/zones/  shifts/  shifts/<id>/capacity/  shifts/<id>/resolve/
/organizer/events/<id>/registrations/  announcements/
/zone/                           assigned zones, shifts/<id>/volunteers/, attendance/<signup>/ (POST)
/manage/                         admin dashboard
/manage/users/  roles/  events/  zones/  registrations/  announcements/  audit/  settings/
ws://…/ws/events/<id>/   /ws/zones/<id>/   /ws/me/   /ws/admin/
GET /api/events/<id>/state/      snapshot used after reconnect
```

## 6. Workflows

**Registration (single transaction)**

```text
POST register -> authenticated? -> atomic:
  lock shift row (select_for_update)
  event PUBLISHED and shift OPEN?
  no active signup for this volunteer+shift?
  active count < capacity?
  no overlap: new_start < existing_end AND new_end > existing_start (active signups only)
  create Signup(CONFIRMED) + AuditLog + Notification
  on_commit -> broadcast to event/zone groups and user group
```

**Withdrawal**: allowed only if `now <= shift.start - cutoff_hours`; sets `WITHDRAWN` + `withdrawn_at` (row kept), frees the seat, audit + notification + broadcast.

**Capacity reduction (CP-5)**

```text
Organizer sets capacity 15 while active = 18
  -> save new capacity, keep all 18 signups
  -> shift.status = OVER_CAPACITY, new registrations blocked
  -> warning banner (organizer, admin) + audit(old=20,new=15)
  -> resolution by owner/admin: raise capacity OR cancel selected signups (reason, notify)
  -> when active <= capacity, status returns to OPEN
```

**Event cancellation**: status CANCELLED, registrations blocked, signups and attendance preserved, notifications to registered volunteers, audit entry, broadcast.

**Real-time**: connect -> authenticate session -> authorize group (role + object scope) -> send snapshot. Messages carry an event id and version so duplicates are ignored; on reconnect the client re-fetches state.

**Discovery (FR-09)**: `Event.objects.filter(status=PUBLISHED, ...)` plus `location__city=<session city>` unless All Events is on. Changing the city or toggle only updates the session; signups are never touched.

## 7. UI page structure

Public: Landing, Register, Login. Volunteer: Dashboard, Discovery, Event details, My Schedule, Notifications, Profile. Organizer: Dashboard, Event form, Event list (all events, own editable), Shifts, Registrations, Announcements. Zone Lead: Dashboard, Assigned zones, Shift volunteers, Attendance. Admin: Dashboard, Users, Roles, Events, Zones, Registrations, Announcements, Audit, Settings.

Shared layout: top bar with notification bell (live badge), responsive sidebar that collapses to a drawer on mobile, toast area, live-connection indicator.

## 8. Design system – sky blue and white

Palette (CSS variables in `static/css/theme.css`):

| Token | Value | Use |
|---|---|---|
| `--sky-50` | `#F0F9FF` | page background |
| `--sky-100` | `#E0F2FE` | soft panels, hover fills |
| `--sky-200` | `#BAE6FD` | borders, progress track |
| `--sky-400` | `#38BDF8` | accents, icons |
| `--sky-500` | `#0EA5E9` | primary buttons |
| `--sky-600` | `#0284C7` | button hover, links |
| `--sky-800` | `#075985` | headings / strong text |
| `--white` | `#FFFFFF` | cards, surfaces |

Status colors stay muted (soft green, amber, red) so the sky blue and white look dominates.

Motion and polish (all respect `prefers-reduced-motion`):
- Cards lift with a soft blue shadow on hover; buttons get a sheen sweep and slight press scale.
- Icons: inline SVG sprite (no dependency); icons nudge, rotate or bounce on hover (bell rings, arrows slide, checkmarks draw).
- Page load: staggered fade-and-rise of cards; stat numbers count up.
- Capacity bars animate their fill; a bar turns amber near full and red when over capacity.
- Live pulse dot for WebSocket status; new items flash a sky-blue highlight; toasts slide in.
- Skeleton shimmer while loading; smooth sidebar and modal transitions.
- Typography: Inter / Plus Jakarta Sans with a system-font fallback; generous spacing and large readable text.

## 9. Risks and open points
- Concurrency test needs PostgreSQL (D1); confirm a Postgres server can be started in the environment during Phase 2.
- The two-browser demo (CP-4) must be run on your machine; I can verify consumers and flows with automated tests.
- P1–P6 need your confirmation before Phase 2.
