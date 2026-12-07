# Demo guide

Total time about 12 minutes. Use two browser windows that do **not** share a login: one normal window and one private (incognito) window, side by side.

## Before the demo (once)

```bash
sudo pg_ctlcluster 16 main start        # if PostgreSQL is not running
source .venv/bin/activate
# fresh database + migrations, then:
python manage.py seed_demo
python manage.py check_consistency      # expect: All consistency checks passed.
python manage.py runserver              # http://127.0.0.1:8000/
```

Password for every demo account: `Demo-pass-123`.

## Part A – live demo (CP-4)

| Step | Window 1 | Window 2 | What to point out |
|---|---|---|---|
| 1 | Log in as `organizer1`. Open **Events → Tree Plantation** | Log in as `volunteer15`. **Find events**, turn on **All Events** | City and venue on every card; the filter status line; "Live" indicator top bar |
| 2 | Click **Registrations** (keeps the page open) | Open **Tree Plantation**; note "4 of 10 seats" on *Morning planting* | Seat bar and counts |
| 3 | Watch | Click **Register** on *Morning planting* | **Update 1:** window 1 shows 5 of 10 and a toast "… registered" without reloading; volunteer sees a confirmation and a bell notification |
| 4 | Watch | Still as `volunteer15`: open **Food Distribution** → *Meal packing* shows **Full** (3 of 3). Open **Tree Plantation** again: *Morning planting* now shows "You're registered" and a **Withdraw** button, with the deadline | Server-side rules: full shift refused, no duplicate button, withdrawal deadline shown. (Overlap refusal and adjacent shifts are covered by tests; *Late morning planting* starts exactly when *Morning planting* ends, so a volunteer can take both) |
| 5 | Log out; log in as `zonelead1`; **Attendance → Riverbank crew** | – | Shift already started; five volunteers pending |
| 6 | Click **Present** for one volunteer | – | **Update 2:** status and "last marked by zonelead1, time" change; click **Absent** to show it is editable |
| 7 | Log in again as `organizer1` (window 1): **Events → River Cleanup Drive → Announce**; send an announcement | Window 2: log in as `volunteer1` (registered on the running shift) and keep the page open before sending; the bell badge appears live | **Update 3:** announcement notification arrives without refreshing |
| 8 | Log out; log in as `admin_demo`; **Audit history** | – | Every step above, with time, person, action, before and after values. Filter by action `signup.` or by outcome `failure` |

The three timestamped updates for the checkpoint are steps 3, 6 and 7; the audit page shows their timestamps.

**Showing a reconnection:** in window 2 open the browser's developer tools → Network → set "Offline" for a few seconds, register someone from window 1's account in the meantime, then go back online. The indicator changes to "Reconnecting" and back to "Live", and the page catches up from the database.

## Part B – hidden challenge: capacity reduction (CP-5)

Use `organizer2` and the *Registration desk* shift of **Blood Donation Camp** (capacity 20, 18 registered).

1. Window 2: log in as `volunteer1`, open **Blood Donation Camp** and keep it open.
2. Window 1: log in as `organizer2`, open **Events → Blood Donation Camp → Registrations**: shift shows 18 of 20.
3. Window 1: open the shift (**Edit**), change capacity to **15**, save.
4. Point out:
   - You land on the **resolve page** with the warning "18 volunteers are registered but there are only 15 seats. Nobody has been removed."
   - Window 2 shows the "Refresh" banner live; after refresh the shift cannot be registered.
   - Nobody was removed (18 registrations still listed).
5. In window 2 try to register (`volunteer1` is not on this shift) – the server refuses with "over capacity".
6. Resolve: tick three volunteers, type a reason ("Capacity reduced"), **Cancel selected registrations**. The shift returns to Open with 15 of 15; the cancelled volunteers see a notification with the reason.
7. Show **Audit history** (log in as `admin_demo`) → filter action `shift.` : `shift.updated`, `shift.over_capacity`, `shift.over_capacity_resolved`, and `signup.cancelled` x3.
8. Optional: run `python manage.py check_consistency` → still passes.

To repeat the challenge, set the shift back with the Django shell or reseed on a fresh database.

## Possible live changes a mentor may ask for

| Request | Where to change |
|---|---|
| Different maximum seats | `shifts/models.py` → `MAX_CAPACITY` (shift form and database check follow) |
| Different shift length limits | `shifts/models.py` → `MIN_DURATION`, `MAX_DURATION` |
| Different withdrawal deadline default | `Event.withdrawal_cutoff_hours` default in `events/models.py` (needs a migration) |
| Allow attendance before the shift starts | `attendance/services.py` → the `not_started` check |
| Different lockout rule | `accounts/throttle.py` → `MAX_FAILURES`, `LOCK_SECONDS` |
| Add a notification | call `notifications.services.notify(...)` inside the service's transaction |

After any change run `python -m pytest -q`.

## If something goes wrong

| Symptom | Fix |
|---|---|
| "could not connect to server" | `sudo pg_ctlcluster 16 main start` |
| Page loads without styling or "Live" never turns green | use `python manage.py runserver` (not a plain WSGI server) and hard-refresh |
| "Reconnecting" stays on | the server is down or you were logged out; log in again |
| Demo data command says data exists | already seeded; reuse it or recreate the database |
