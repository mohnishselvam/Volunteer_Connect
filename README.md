# VolunteerConnect – Live Shift Planner

Cybernaut mini project. A web application where volunteers find events and sign up for shifts, organizers manage events and shifts, zone leads mark attendance, and administrators manage users and review the audit history. Seat counts, registrations and announcements update live in every open browser.

Django 5.2 · PostgreSQL · Django Channels (WebSockets) · sky blue and white UI (custom CSS, no frontend framework).

**Status:** all 11 phases complete. 273 automated tests pass. See `docs/REQUIREMENTS_CHECKLIST.md` for what is verified and how, and the "Known limitations" section below.

## Quick start (about 5 minutes)

You need Python 3.11+ and PostgreSQL (tested with Python 3.13 and PostgreSQL 16).

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 1. PostgreSQL: one role and one database
sudo -u postgres psql -c "create role vc_user with login createdb password 'choose-a-password';"
sudo -u postgres psql -c "create database volunteerconnect owner vc_user;"

# 2. Settings
cp .env.example .env     # set DB_PASSWORD (same password) and DJANGO_SECRET_KEY

# 3. Database, demo data, run
python manage.py migrate
python manage.py seed_demo            # optional: demo users, events, shifts (password Demo-pass-123)
python manage.py runserver            # Daphne serves HTTP and WebSockets; open http://127.0.0.1:8000/
```

Without demo data, create your own administrator with `python manage.py createsuperuser`, sign in, open **Users** and give people their roles. Anyone can sign up at `/accounts/register/` and starts as a Volunteer.

### Demo accounts (after `seed_demo`, password `Demo-pass-123`)

| Role | Usernames |
|---|---|
| Administrator | `admin_demo` |
| Organizer | `organizer1`, `organizer2` |
| Zone Lead | `zonelead1`, `zonelead2` (own the "Gate A", "Gate B" and "Riverbank" zones) |
| Volunteer | `volunteer1` … `volunteer20` |

`seed_demo` refuses to run a second time. To start over, drop and recreate the database and run `migrate` again.

## The four roles

| Role | Can do |
|---|---|
| Volunteer | Browse events by city or **All Events**, register for shifts, withdraw before the deadline, see their schedule, notifications and announcements |
| Organizer | Create and manage their own events, zones and shifts; publish; see registrations; remove volunteers with a reason; resolve over-capacity shifts; post announcements; view (but not edit) other organizers' events |
| Zone Lead | See shifts in their assigned zones; mark attendance (Present / Absent / Pending, editable, history kept) |
| Administrator | Everything above for all events, plus user and role management and the audit history |

Every restriction is enforced on the server, not by hiding buttons.

## Useful commands

```bash
python -m pytest -q                      # 273 tests (needs PostgreSQL; creates its own test database)
python manage.py check_consistency       # verifies capacity, duplicate, overlap and timestamp rules in the database
python manage.py check --deploy          # production readiness (run with DJANGO_DEBUG=false and a real secret key)
```

## Configuration (`.env`)

| Variable | Meaning |
|---|---|
| `DJANGO_SECRET_KEY` | Required. With `DJANGO_DEBUG=false` it must be 50+ characters or the app refuses to start |
| `DJANGO_DEBUG` | `True` for development. `False` turns on HTTPS redirect, HSTS and secure cookies |
| `DJANGO_ALLOWED_HOSTS` | Comma separated host names |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | PostgreSQL connection |
| `REDIS_URL` | Empty = in-memory live updates (single process). Set it to run several server processes (not tested here) |
| `DJANGO_BEHIND_PROXY`, `DJANGO_SSL_REDIRECT`, `DJANGO_HSTS_SECONDS` | Production options |

`DB_ENGINE=sqlite` exists for a quick look only. The registration concurrency tests need PostgreSQL row locks.

## Project layout

```
config/          settings, URLs, ASGI (HTTP + WebSocket)
accounts/        custom user, roles, sign-in with lockout, dashboards, user management
locations/       city + venue
events/          events, status flow, volunteer browsing and city discovery
shifts/          zones, shifts, capacity rules, over-capacity resolution
registrations/   sign-up, withdrawal, schedule, consistency command
attendance/      attendance with history
announcements/   announcements and who may see them
notifications/   stored notifications and inbox
audit/           append-only audit log and admin page
realtime/        WebSocket consumer, authorization, after-commit broadcasts
templates/ static/   UI
tests/           273 tests
docs/            report, diagrams, screenshots, demo guide, viva Q&A, checklist
```

## Documentation

| File | Contents |
|---|---|
| `docs/PROJECT_REPORT.md` (and `.pdf`) | Full project report |
| `docs/REQUIREMENTS_CHECKLIST.md` | Every requirement and acceptance item with evidence |
| `docs/DEMO_GUIDE.md` | Step by step script for the live demo and the capacity-reduction challenge |
| `docs/VIVA_QA.md` | Likely viva questions with answers |
| `docs/diagrams/` | ER, architecture and workflow diagrams (PNG and Mermaid source) |
| `docs/screenshots/` | Screenshots of every role's pages (desktop and phone) |
| `TECHNICAL_DECISIONS.md` | Every policy decision and why |
| `TEST_REPORT.md` | Test results per phase and known gaps |
| `PROJECT_PROGRESS.md` | What was built in each phase |
| `docs/PHASE1_ARCHITECTURE.md` | Original design (the as-built design is in the report) |

## Deploying (for example on Render)

Needs a host that allows WebSockets, a PostgreSQL database and the Daphne server.

- Build command: `./build.sh` (installs packages, collects static files, migrates)
- Start command: `daphne -b 0.0.0.0 -p $PORT config.asgi:application`
- Environment: `DJANGO_DEBUG=false`, `DJANGO_SECRET_KEY` (50+ random characters), `DJANGO_ALLOWED_HOSTS=your-app.onrender.com`, `DJANGO_CSRF_TRUSTED_ORIGINS=https://your-app.onrender.com`, `DJANGO_BEHIND_PROXY=true`, and `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` from the host's database page.
- Once: `python manage.py createsuperuser` (or `seed_demo` for demo data).
- Static files are served by WhiteNoise. Checked locally with debug off (pages and CSS load); not yet deployed to a real host. One server process works with the default in-memory live-update layer.

## Known limitations

- Live updates use an in-memory channel layer by default; running several server processes needs Redis, which has not been tested.
- The sign-in lockout counter is per process unless a shared cache is configured.
- No Content-Security-Policy header (a few pages use inline handlers).
- Responsive layout was verified with headless Chromium at desktop and phone widths, not on physical devices; no screen-reader testing.
- A WebSocket opened before a session expires stays open until logout, deactivation, a role change or a reconnect.
