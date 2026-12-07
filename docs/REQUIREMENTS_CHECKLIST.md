# Requirements checklist with evidence

Legend: **Verified** = automated test and/or recorded manual check. **Partly** = works, with a stated gap. Nothing is marked complete without evidence. Test files are in `tests/`; run `python -m pytest -q`.

## Acceptance criteria (section 16 of the brief)

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | Four roles work correctly | Verified | `test_accounts.py` (role helpers, dashboards, admin role changes); `test_security.py::test_role_restricted_urls_return_403_to_other_roles_and_nothing_crashes` |
| 2 | Authentication works | Verified | `test_accounts.py` (register, login, logout, errors, hashing); `test_security.py` lockout tests |
| 3 | Backend authorization works | Verified | `test_security.py::test_anonymous_users_cannot_reach_any_protected_page_or_action` (every URL), role test above, `test_events_shifts.py` (organizer scope), `test_phase7.py` |
| 4 | Organizer event management works | Verified | `test_events_shifts.py` (create, edit, publish, cancel, permissions) |
| 5 | Shift management works | Verified | `test_events_shifts.py` (validation limits, zones, close/reopen) |
| 6 | Volunteer registration works | Verified | `test_registration.py` |
| 7 | Duplicate registration prevented | Verified | `test_registration.py`; `test_concurrency.py::test_one_volunteer_double_clicking_creates_a_single_registration`; database partial unique index |
| 8 | Capacity enforced | Verified | `test_registration.py`; concurrency tests |
| 9 | Concurrent registration handled safely | Verified | `test_concurrency.py`: 10 threads for 1 seat → exactly 1 wins; 12 for 3 → exactly 3; run repeatedly with no flakiness. PostgreSQL only |
| 10 | Scheduling conflicts prevented | Verified | `test_registration.py` (overlap refused, adjacent allowed); `test_concurrency.py::test_one_volunteer_cannot_win_two_overlapping_shifts_at_the_same_time` |
| 11 | Withdrawal works | Verified | `test_registration.py` (deadline, seat release, history, re-registration) |
| 12 | Personal schedules work | Verified | `test_registration.py` (schedule), `test_discovery.py::test_schedule_shows_registrations_from_every_city_whatever_the_filter` |
| 13 | Attendance works | Verified | `test_phase7.py` (mark, edit with history, permissions, timing) |
| 14 | Announcements work | Verified | `test_phase7.py` (audience, permissions, visibility per role) |
| 15 | Audit history works | Verified | `test_security.py` (admin page, filters, append-only, no secrets); audit assertions across suites; screenshot `docs/screenshots/a-audit-d.png` |
| 16 | City-based discovery works | Verified | `test_discovery.py` |
| 17 | All Events mode works | Verified | `test_discovery.py::test_all_events_shows_every_city_with_city_and_venue_visible` |
| 18 | City and venue are visible | Verified | same test; screenshot `v-browse-all-d.png` |
| 19 | Cross-city registration works | Verified | `test_discovery.py::test_a_volunteer_can_register_for_an_event_outside_their_selected_city` and the rules test beside it |
| 20 | Filters do not affect registrations | Verified | `test_discovery.py::test_changing_the_city_or_toggle_never_changes_registrations` (every row compared before and after) |
| 21 | Real-time updates work | Verified | `test_realtime.py` (live seats, registrations, attendance, announcements, event status, notifications) and a two-browser manual run (organizer page 0 → 1 seats without reload). Single process, in-memory layer |
| 22 | WebSocket permissions work | Verified | `test_realtime.py::test_subscription_rules_per_role` (15 cases), anonymous/deactivated refused, volunteers never receive staff messages |
| 23 | Capacity reduction handled safely | Verified | `test_registration.py` (capacity-reduction section, 10 tests); `test_polish.py::test_mentor_capacity_scenario_through_the_web_pages`; two-browser manual run |
| 24 | Responsive UI works | Partly | 24 pages at 1280 px and 390 px in headless Chromium: no sideways scroll, no unlabelled fields, no console errors; `test_polish.py` checks the phone-layout markup. Not tested on physical devices or other browsers |
| 25 | Automated tests pass | Verified | 273 passed, 0 failed (also from a clean install) |
| 26 | Documentation complete | Verified | README, report (+PDF), this checklist, demo guide, viva Q&A, technical decisions, test report, progress log, diagrams, screenshots |
| 27 | Setup is reproducible | Verified | Clean virtual environment + new database from the delivered zip: `migrate`, `seed_demo`, `check_consistency`, 273 tests all passed |

## Functional requirements

| FR | Status | Notes |
|---|---|---|
| FR-01 Authentication and roles | Verified | Custom user model created before the first migration; Django password hashing; lockout after 5 failures |
| FR-02 Event management | Verified | Draft / Published / Completed / Cancelled; only published, not-yet-ended events appear to volunteers |
| FR-03 Shift management | Verified | Times, 15 min–12 h, inside the event, capacity 1–5000, zone must belong to the event |
| FR-04 Volunteer registration | Verified | All eight checks on the server inside one transaction; timestamps and status stored; clear messages |
| FR-05 Personal schedule | Verified | Event, city, venue, shift, date, times, status; upcoming and past |
| FR-06 Attendance | Verified | Present / Absent / Pending, who and when recorded, history kept, only authorized roles |
| FR-07 Announcements and notifications | Verified | Stored per user; sent for registration, withdrawal, organizer cancellation, event cancellation and announcements. In-app only (no email/SMS) |
| FR-08 Real-time and audit | Verified | After-commit broadcasts, authenticated and authorized sockets, snapshot on reconnect, append-only audit log |
| FR-09 Location discovery | Verified | Database filtering, session city, All Events, indexes |

## Business rules 6.1 – 6.7

| Rule | Status | Evidence |
|---|---|---|
| 6.1 Duplicate registration | Verified | service check + partial unique index + concurrency test |
| 6.2 Capacity | Verified | row lock + count; concurrency tests |
| 6.3 Scheduling conflicts | Verified | half-open interval; adjacent allowed |
| 6.4 Withdrawal | Verified | status change, seat released, history and audit kept |
| 6.5 Capacity reduction | Verified | see criterion 23 |
| 6.6 Event cancellation | Verified | `test_registration.py`, `test_phase7.py` (volunteers and zone leads notified, history kept) |
| 6.7 Location independence | Verified | see criterion 20 |

## Mentor checkpoints

| CP | Deliverable | Where |
|---|---|---|
| CP-1 Proposal | Problem, objectives, scope, requirements, technology | `docs/PROJECT_REPORT.md` sections 1–5 |
| CP-2 Design | Architecture, ER diagram, role matrix, workflows, wireframes | report sections 6–11, `docs/diagrams/`, `docs/PHASE1_ARCHITECTURE.md`; the screenshots show the built pages |
| CP-3 Core build | Auth, roles, events, shifts, registration, discovery, tests | the application and 273 tests |
| CP-4 Live demo | Two browsers, live capacity, attendance, timestamped updates, audit | `docs/DEMO_GUIDE.md` part A |
| CP-5 Hidden challenge | Safe capacity reduction | `docs/DEMO_GUIDE.md` part B |
| CP-6 Defense and submission | Code, database design, tests, report, screenshots, install guide, demo, viva | this repository |

## Known gaps (also in the README)

Redis not tested · per-process lockout counter · no Content-Security-Policy · no physical-device or screen-reader testing · live socket stays open until logout, deactivation, role change or reconnect · notifications are in-app only.
