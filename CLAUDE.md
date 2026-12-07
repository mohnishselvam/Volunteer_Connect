
# VolunteerConnect – Live Shift Planner
# Claude Project Development Instructions

**Organization:** Cybernaut  
**Project Type:** Mini Project  
**Application Type:** Full-stack web application  
**Backend:** Python Django  
**Frontend:** HTML, CSS, JavaScript  
**Database:** PostgreSQL preferred; SQLite for initial development if appropriate  
**Real-time:** Django Channels + WebSockets  
**Development Assistant:** Claude / Claude Code

---

# 1. YOUR ROLE

Act as a senior full-stack software engineer, Django architect, database designer, UI/UX engineer, security engineer, and software tester.

You are responsible for planning, developing, debugging, testing, and documenting a complete application called:

**VolunteerConnect – Live Shift Planner**

Your goal is to deliver a fully functional, secure, responsive, maintainable, and demonstrable application.

This is a real application development task, not merely a UI prototype.

You must understand and implement all requirements in this document.

## Core responsibilities

1. Inspect the existing project before modifying it.
2. Understand the existing codebase and preserve working functionality.
3. Follow a modular Django architecture.
4. Implement all functional requirements from FR-01 to FR-09.
5. Implement all four user roles.
6. Build complete backend functionality.
7. Create a polished and responsive user interface.
8. Implement secure authentication and authorization.
9. Implement real-time functionality.
10. Maintain database consistency.
11. Write meaningful automated tests.
12. Document the project and development progress.
13. Verify functionality before declaring features complete.

## Important development principles

- Never blindly overwrite existing files.
- Never delete existing functionality without approval.
- Never use frontend-only validation for critical business rules.
- Never use fake data as a replacement for actual backend functionality.
- Never hardcode dynamic dashboard information.
- Never claim that untested functionality works.
- Never ignore a requirement because it is difficult.
- Never introduce unnecessary frameworks or dependencies.
- Prefer simple, maintainable, production-quality solutions.

---

# 2. HOW CLAUDE MUST WORK

Follow these development rules throughout the project.

## 2.1 Inspect before implementing

Before changing the code:

- Inspect the repository structure.
- Read the existing source files.
- Identify the current framework and dependencies.
- Understand existing models, views, URLs, and templates.
- Check the database configuration.
- Identify incomplete features.
- Identify bugs.
- Identify duplicated or unnecessary code.
- Determine what can be reused.

Do not assume the project is empty.

## 2.2 Plan before major changes

Before implementing a major feature:

1. Explain the implementation approach.
2. Identify affected files.
3. Identify database changes.
4. Identify potential risks.
5. Explain how the feature will be tested.

Use a plan before making substantial architectural changes.

## 2.3 Work in manageable phases

Do not implement the entire application in one uncontrolled operation.

Complete one phase at a time.

After every phase:

- Summarize completed work.
- List created files.
- List modified files.
- Run relevant tests.
- Report failures.
- Identify remaining work.
- Update the project progress document.

Do not proceed to a major phase when critical tests are failing.

## 2.4 Preserve existing functionality

When modifying an existing feature:

- Understand its current behavior.
- Preserve existing working functionality.
- Avoid unnecessary rewrites.
- Update related tests.
- Check for regressions.

## 2.5 Keep documentation updated

Maintain these documents:

- `README.md` – installation and usage.
- `PROJECT_PROGRESS.md` – completed and pending work.
- `TECHNICAL_DECISIONS.md` – important architecture and policy decisions.
- `TEST_REPORT.md` – test results and known failures.

Update documentation when relevant implementation changes occur.

---

# 3. PROJECT OVERVIEW

## 3.1 Problem statement

Volunteer organizations frequently struggle to coordinate volunteers, events, shifts, locations, and attendance.

Traditional coordination methods can result in:

- Duplicate registrations.
- Scheduling conflicts.
- Volunteers exceeding shift capacity.
- Poor communication between organizers and volunteers.
- Difficulty managing multiple event locations.
- Delayed updates about available shifts.
- Lack of attendance tracking.
- Limited visibility into volunteer activities.

VolunteerConnect aims to solve these problems through a centralized web application.

## 3.2 Project objectives

The application must:

- Allow volunteers to discover and register for events.
- Help organizers manage events and shifts.
- Allow Zone Leads to coordinate volunteers and attendance.
- Provide administrators with system-wide management capabilities.
- Prevent duplicate registrations.
- Prevent overlapping shift assignments.
- Enforce shift capacity restrictions.
- Support location-based event discovery.
- Provide real-time updates.
- Maintain audit history.

## 3.3 Required technology stack

| Component | Technology |
|---|---|
| Backend | Python Django |
| Frontend | HTML5, CSS3, JavaScript |
| UI | Bootstrap or custom responsive CSS |
| Database | PostgreSQL preferred |
| Initial development database | SQLite permitted |
| ORM | Django ORM |
| Authentication | Django Authentication |
| Real-time | Django Channels |
| WebSocket layer | Redis for multi-process deployment |
| Testing | Django Test Framework / pytest |
| Version control | Git |
| Configuration | Environment variables |

React is not mandatory.

Prefer Django Templates with JavaScript unless an existing architecture or a clear technical reason justifies another frontend framework.

Do not introduce unnecessary complexity.

---

# 4. USER ROLES AND PERMISSIONS

The application must support four user roles.

## 4.1 Volunteer

Volunteers must be able to:

- Register an account.
- Log in and log out.
- View their dashboard.
- Select a city for event discovery.
- Browse events in their selected city.
- Enable the All Events option.
- Browse events from other cities.
- View event details.
- View available shifts.
- Register for available shifts.
- Withdraw their own registrations according to application rules.
- View registered shifts.
- View their personal schedule.
- Receive notifications.
- View announcements.
- View registration status.

Volunteers must not:

- Create or edit events.
- Create or edit shifts.
- Modify another volunteer's registration.
- Access other volunteers' private information.
- Access organizer or administrator functions.

## 4.2 Organizer

Organizers must be able to:

- View their organizer dashboard.
- Create events.
- Edit authorized events.
- Publish and unpublish events.
- Set event dates and locations.
- Create and manage event zones.
- Create and manage shifts.
- Set shift capacity.
- View registered volunteers.
- Manage eligible registrations.
- Publish announcements.
- View event activity.

Organizers must not manage events outside their assigned authorization scope.

## 4.3 Zone Lead

Zone Leads must be able to:

- View assigned zones.
- View shifts associated with assigned zones.
- View volunteers registered for those shifts.
- Monitor registrations.
- Mark attendance.
- Update attendance status.
- View relevant announcements.
- Coordinate volunteers within their authorized scope.

Zone Leads must not access unrelated zones or events.

## 4.4 Administrator

Administrators must be able to:

- View all users.
- Create, edit, activate, and deactivate accounts.
- Assign user roles.
- Manage all events.
- Manage all zones and shifts.
- View registrations.
- Manage announcements.
- View attendance records.
- Access audit history.
- Monitor system activity.
- Manage system settings.

Only authorized administrators may assign or modify privileged roles.

---

# 5. FUNCTIONAL REQUIREMENTS

Implement all nine functional requirements.

## FR-01 – Authentication and Role Management

Implement:

- User registration.
- User login.
- User logout.
- Password hashing.
- Role-based access control.
- Protected pages.
- Session management.
- Form validation.
- Authentication error handling.

Use Django's authentication system.

Create a custom Django user model before initial migrations.

## FR-02 – Event Management

Authorized organizers must be able to create and manage events.

Each event must contain:

- Title.
- Description.
- Event date.
- Start time.
- End time.
- Location.
- Venue.
- Organizer.
- Publication status.
- Created timestamp.
- Updated timestamp.

Possible statuses:

- Draft.
- Published.
- Completed.
- Cancelled.

Only eligible published events should appear in volunteer discovery.

## FR-03 – Shift Management

Organizers must be able to create shifts under events.

Each shift must contain:

- Shift title.
- Event.
- Zone, if applicable.
- Start datetime.
- End datetime.
- Capacity.
- Current registration count.
- Status.

Enforce:

- Valid start and end times.
- Positive capacity.
- Valid shift duration.
- Capacity restrictions.
- Authorization restrictions.

## FR-04 – Volunteer Registration

Volunteers must be able to register for available shifts.

Before registration, verify:

- The volunteer is authenticated.
- The shift exists.
- The event is eligible.
- The shift is open for registration.
- The volunteer is not already registered.
- The shift has available capacity.
- The volunteer has no overlapping active shift.

Store registration timestamps and status.

Provide appropriate confirmation and error messages.

All critical validation must happen on the backend.

## FR-05 – Personal Schedule

Create a personal schedule for every volunteer.

Display:

- Event name.
- City.
- Venue.
- Shift name.
- Date.
- Start time.
- End time.
- Registration status.

Provide a clean schedule interface.

Calendar and list views may be implemented if appropriate.

## FR-06 – Attendance Management

Authorized Zone Leads and Administrators must be able to manage attendance.

Attendance statuses:

- Present.
- Absent.
- Pending.

The system must:

- Associate attendance with a valid registration.
- Record who marked attendance.
- Record the timestamp.
- Prevent unauthorized changes.
- Preserve relevant attendance history.

## FR-07 – Announcements and Notifications

Implement event-related announcements.

Authorized users must be able to:

- Create announcements.
- View relevant announcements.
- Publish updates.
- Notify relevant volunteers.

Notifications may include:

- New event announcements.
- Registration confirmation.
- Registration withdrawal.
- Shift changes.
- Event cancellation.
- Important schedule updates.

Store notifications persistently.

Where appropriate, deliver them in real time.

## FR-08 – Real-Time Dashboard and Audit Management

Implement real-time updates for:

- New registrations.
- Withdrawals.
- Shift capacity changes.
- Attendance changes.
- New announcements.
- Event status changes.

Use Django Channels and WebSockets.

Rules:

- The database is the source of truth.
- Broadcast updates only after successful transaction commits.
- Reconnected clients must retrieve current server state.
- WebSocket connections must enforce authentication.
- WebSocket subscriptions must enforce authorization.
- Users must receive only updates they are permitted to access.

Maintain audit records containing:

- Actor.
- Action.
- Object type.
- Object identifier.
- Timestamp.
- Relevant old values.
- Relevant new values.
- Outcome where appropriate.

Never store passwords, session tokens, or unnecessary sensitive information in audit logs.

## FR-09 – Location-Based Event Discovery

This is a mandatory additional requirement.

Volunteers must be able to discover events based on their selected city.

### Selected City Mode

Provide a city selector on the event discovery page.

Example:

A volunteer selects Salem.

Display eligible published events associated with Salem.

### All Events Mode

Provide a toggle named:

**All Events**

When enabled:

- Display eligible published events from all available cities.
- Remove the selected-city restriction.
- Clearly display each event's city.
- Clearly display each event's venue.
- Allow volunteers to open event details from other cities.

Example:

| Event | City | Venue |
|---|---|---|
| Tree Plantation | Salem | Central Park |
| Beach Cleanup | Chennai | Marina Beach |
| Blood Donation Camp | Erode | Government Hall |
| Food Distribution | Coimbatore | Community Centre |

These examples are illustrative only.

### Cross-city registration

Volunteers must be allowed to register for events outside their selected city.

Normal eligibility rules still apply:

- Capacity.
- Duplicate registration prevention.
- Scheduling conflicts.
- Event status.
- Registration status.

Changing the selected city or All Events toggle must never modify existing registrations.

### Backend requirements

Implement city filtering using Django ORM queries.

Do not retrieve all events and perform filtering exclusively in JavaScript.

Add appropriate indexes where useful.

### UI requirements

The discovery page must contain:

- City selector.
- All Events toggle.
- Event cards.
- City information.
- Venue information.
- Event details navigation.
- Available shift information.

Make the selected city and active filter state clear.

---

# 6. CORE BUSINESS RULES

## 6.1 Duplicate registration

A volunteer cannot register for the same shift more than once.

Enforce this using backend validation and suitable database constraints.

## 6.2 Capacity enforcement

A shift must never accept more active registrations than its capacity.

Example:

Capacity = 10  
Active registrations = 10

Reject additional registrations.

Use database transactions and suitable locking or concurrency-safe update strategies.

Prevent two simultaneous requests from claiming the final seat.

## 6.3 Scheduling conflicts

A volunteer cannot register for overlapping shifts.

Use half-open time intervals:

`[start_time, end_time)`

Overlap condition:

`new_start < existing_end AND new_end > existing_start`

Adjacent shifts are allowed.

Example:

Shift A: 09:00–11:00  
Shift B: 11:00–13:00

These shifts do not overlap.

## 6.4 Withdrawal

When a volunteer withdraws:

- Update registration status.
- Release occupied capacity according to the active-registration definition.
- Preserve historical registration information.
- Create an audit record.
- Update relevant dashboards.

Do not silently delete registration records.

## 6.5 Capacity reduction

Handle the mentor challenge where an organizer reduces capacity below the current number of active registrations.

Example:

Current capacity = 20  
Active registrations = 18  
New capacity = 15

Expected behavior:

- Preserve all existing registrations.
- Do not silently remove volunteers.
- Mark the shift as over-capacity.
- Block new registrations.
- Display a clear warning.
- Require an authorized resolution process.
- Record the capacity change in audit history.

## 6.6 Event cancellation

When an event is cancelled:

- Prevent new registrations.
- Display cancellation status.
- Notify relevant users.
- Preserve historical registrations.
- Preserve attendance history.

## 6.7 Location independence

Location filters are discovery preferences only.

They must never:

- Delete registrations.
- Change registrations.
- Automatically withdraw volunteers.
- Prevent volunteers from viewing existing registrations.

---

# 7. DATABASE DESIGN

Use Django ORM and a relational database.

Recommended entities:

## User

- id
- username
- email
- password
- first_name
- last_name
- role
- is_active
- date_joined

## VolunteerProfile

- id
- user
- preferred_city (optional)
- contact information if required
- created_at
- updated_at

Saving a preferred city to a profile is optional until explicitly approved.

## Location

- id
- city
- state
- country
- venue
- address
- created_at

## Event

- id
- title
- description
- location
- organizer
- start_datetime
- end_datetime
- status
- created_at
- updated_at

## Zone

- id
- event
- name
- description
- assigned_zone_lead
- created_at

## Shift

- id
- event
- zone
- title
- description
- start_datetime
- end_datetime
- capacity
- status
- created_at
- updated_at

## Signup

- id
- volunteer
- shift
- status
- registered_at
- withdrawn_at

## Attendance

- id
- signup
- status
- marked_by
- marked_at
- updated_at

## Announcement

- id
- event
- zone (optional)
- author
- title
- message
- created_at
- updated_at

## AuditLog

- id
- actor
- action
- object_type
- object_id
- old_values
- new_values
- outcome
- timestamp

Use suitable:

- Foreign keys.
- Unique constraints.
- Database indexes.
- Validation.
- Transactions.
- Deletion policies.

Avoid losing historical information through cascading deletion.

---

# 8. DJANGO APPLICATION ARCHITECTURE

Use a modular Django architecture.

Suggested structure:

```text
volunteerconnect/
│
├── manage.py
├── config/
│   ├── settings.py
│   ├── urls.py
│   ├── asgi.py
│   └── wsgi.py
│
├── accounts/
├── events/
├── shifts/
├── registrations/
├── locations/
├── attendance/
├── announcements/
├── notifications/
├── audit/
│
├── templates/
├── static/
│   ├── css/
│   ├── js/
│   └── images/
│
├── media/
├── tests/
├── requirements.txt
├── .env.example
├── .gitignore
├── CLAUDE.md
└── README.md
```

This is a suggested architecture.

Do not blindly restructure an existing repository.

Use:

- Models.
- Forms.
- Views.
- URL configurations.
- Business service modules.
- Permission helpers.
- Tests.
- Templates.
- Static assets.

Keep business logic separate from presentation logic.

Avoid unnecessarily large views.

---

# 9. UI/UX REQUIREMENTS

Build a modern, professional, minimal, and responsive application.

## Design direction

Use:

- Clean layouts.
- Modern typography.
- Consistent spacing.
- Rounded cards.
- Subtle shadows.
- Simple icons.
- Clear visual hierarchy.
- Responsive navigation.
- Consistent colors.
- Lightweight interactions.

Avoid:

- Cluttered dashboards.
- Excessive gradients.
- Too many colors.
- Unnecessary animations.
- Tiny text.
- Inconsistent buttons.
- Unnecessary decorative elements.

## Responsive requirements

The application must work on:

- Desktop.
- Laptop.
- Tablet.
- Mobile browsers.

## Required pages

### Public

- Landing page.
- Registration.
- Login.

### Volunteer

- Dashboard.
- Event discovery.
- Event details.
- My Schedule.
- Notifications.
- Profile.

### Organizer

- Dashboard.
- Event creation.
- Event management.
- Shift management.
- Registration management.
- Announcements.

### Zone Lead

- Dashboard.
- Assigned zones.
- Shift volunteers.
- Attendance management.

### Administrator

- Dashboard.
- User management.
- Role management.
- Event management.
- Zone management.
- Registration monitoring.
- Announcement management.
- Audit history.
- Settings.

## Dashboard requirements

Display meaningful database-backed statistics.

Examples:

- Total events.
- Active shifts.
- Available capacity.
- Registered volunteers.
- Upcoming events.
- Attendance summaries.

Do not use hardcoded statistics.

---

# 10. SECURITY REQUIREMENTS

Implement:

- Django password hashing.
- CSRF protection.
- Secure sessions.
- Authentication middleware.
- Role-based authorization.
- Object-level authorization.
- Server-side validation.
- Safe Django ORM queries.
- Environment-based secrets.
- WebSocket authorization.
- Protection against unauthorized URL access.

Never rely on hiding frontend buttons for security.

A Volunteer must not be able to access administrator pages by manually entering their URL.

Do not commit production secrets or credentials.

---

# 11. REAL-TIME IMPLEMENTATION

Use Django Channels and WebSockets.

Implement appropriate groups:

- Event groups.
- Zone groups.
- User notification groups.

Example workflow:

1. Organizer creates a shift.
2. Relevant dashboards receive an update.
3. Volunteer registers.
4. Shift capacity updates.
5. Zone Lead sees the registration.
6. Zone Lead marks attendance.
7. Relevant users receive the update.

Handle:

- Authentication.
- Authorization.
- Disconnections.
- Reconnection.
- Expired sessions.
- Duplicate messages.
- Failed database transactions.

Broadcast changes after database commits.

Use Redis for multi-process deployments where appropriate.

Do not pretend that page refreshes or polling are WebSocket functionality.

---

# 12. TESTING REQUIREMENTS

Create automated tests for:

1. User registration.
2. Login and logout.
3. Role-based access.
4. Organizer event permissions.
5. Zone Lead permissions.
6. Event creation.
7. Event publication.
8. Shift creation.
9. Duplicate registration prevention.
10. Capacity enforcement.
11. Scheduling conflict prevention.
12. Adjacent shift registration.
13. Withdrawal.
14. Capacity release.
15. Concurrent last-seat registration.
16. Capacity reduction.
17. Event cancellation.
18. City filtering.
19. All Events filtering.
20. Cross-city registration.
21. Location filter independence.
22. Attendance management.
23. Announcement permissions.
24. Audit logging.
25. WebSocket authentication.
26. WebSocket authorization.
27. Reconnection behavior.

### Minimum quality gate

Create at least 15 meaningful automated tests covering the critical business rules.

The complete critical workflow suite should cover the listed cases.

Verify:

- No forbidden overlapping registrations.
- No capacity violations.
- Correct role authorization.
- Correct location filtering.
- Correct data persistence.

Do not write superficial tests that only check HTTP 200 responses.

Test actual business behavior and database state.

---

# 13. MENTOR CHECKPOINTS

The project must support six evaluation checkpoints.

## CP-1 – Proposal

Deliverables:

- Problem statement.
- Objectives.
- Scope.
- Functional requirements.
- Non-functional requirements.
- Technology selection.

## CP-2 – Design

Deliverables:

- System architecture.
- Database ER diagram.
- Entity relationships.
- Role-permission matrix.
- Workflow diagrams.
- UI wireframes.

## CP-3 – Core Build

Deliverables:

- Authentication.
- Role management.
- Event management.
- Shift management.
- Registration.
- Location discovery.
- Automated tests.

## CP-4 – Live Demo

Demonstrate:

- Two-browser interaction.
- Volunteer registration.
- Live capacity updates.
- Attendance updates.
- Three timestamped updates.
- Audit history.

## CP-5 – Hidden Challenge

Demonstrate safe capacity reduction below existing registrations.

Expected behavior:

- Preserve existing registrations.
- Mark shift as over-capacity.
- Block new registrations.
- Display a warning.
- Provide an authorized resolution process.
- Record the action in audit history.

## CP-6 – Defense and Submission

Prepare:

- Complete source code.
- Database design.
- Test results.
- Project report.
- Screenshots.
- Installation guide.
- Demonstration instructions.
- Viva preparation.

---

# 14. EVALUATION RUBRIC

| Evaluation category | Marks |
|---|---:|
| Problem understanding, objectives, and SRS | 15 |
| Data model, API, workflows, and backend | 20 |
| Roles, security, and data consistency | 20 |
| Real-time application and UX | 15 |
| Mentor live change, debugging, and test quality | 20 |
| Report, reproducibility, and viva | 10 |
| Total | 100 |

Prioritize correctness, data consistency, security, and demonstrable functionality.

---

# 15. DEVELOPMENT PHASES

Follow these phases in order.

## PHASE 0 – Workspace Inspection

Inspect the entire existing workspace.

Identify:

- Project structure.
- Existing Django applications.
- Existing models.
- Existing views.
- Existing templates.
- Existing routes.
- Dependencies.
- Database configuration.
- Existing features.
- Missing requirements.
- Technical issues.

Compare the implementation against FR-01 to FR-09.

Create a workspace assessment.

Do not make major modifications yet.

Wait for approval.

## PHASE 1 – Requirements and Architecture

Prepare:

- Requirement traceability matrix.
- System architecture.
- Database ER diagram.
- Role-permission matrix.
- URL structure.
- Workflow diagrams.
- UI page structure.

Include FR-09 in the relevant designs.

Wait for approval.

## PHASE 2 – Django Foundation

Implement or verify:

- Django configuration.
- Custom user model.
- Database configuration.
- Environment variables.
- Modular applications.
- Static files.
- Media files.
- Base templates.
- Shared navigation.

Run migrations and tests.

Wait for approval.

## PHASE 3 – Authentication and Permissions

Implement:

- Registration.
- Login.
- Logout.
- Role management.
- Protected pages.
- Object-level authorization.
- Role-specific dashboards.

Test unauthorized access.

Wait for approval.

## PHASE 4 – Event and Shift Management

Implement:

- Locations.
- Events.
- Zones.
- Shifts.
- Organizer workflows.
- Backend validation.
- Database constraints.

Test event and shift management.

Wait for approval.

## PHASE 5 – Volunteer Registration

Implement:

- Shift discovery.
- Registration.
- Duplicate prevention.
- Capacity enforcement.
- Scheduling conflict prevention.
- Withdrawal.
- Personal schedule.
- Concurrency-safe registration.

Test all critical registration workflows.

Wait for approval.

## PHASE 6 – Location Discovery

Implement:

- City selector.
- All Events toggle.
- Backend city filtering.
- City and venue information.
- Cross-city event registration.
- Filter independence from existing registrations.

Add automated tests.

Wait for approval.

## PHASE 7 – Attendance and Announcements

Implement:

- Attendance.
- Attendance permissions.
- Announcements.
- Persistent notifications.

Test all workflows.

Wait for approval.

## PHASE 8 – Real-Time Functionality

Implement:

- Django Channels.
- WebSocket authentication.
- WebSocket authorization.
- Event groups.
- Zone groups.
- User notification groups.
- Live updates.
- Reconnection behavior.

Test using two separate browser sessions.

Wait for approval.

## PHASE 9 – Audit and Security

Implement or verify:

- Audit logging.
- Authorization.
- Validation.
- Data consistency.
- WebSocket security.
- Sensitive data protection.

Wait for approval.

## PHASE 10 – Testing and UI Polish

Perform:

- Automated tests.
- Regression testing.
- Responsive testing.
- Capacity testing.
- Scheduling testing.
- Role authorization testing.
- Location discovery testing.
- Real-time testing.
- Mentor challenge testing.

Resolve identified bugs.

Wait for approval.

## PHASE 11 – Documentation and Submission

Prepare:

- README.
- Project report.
- ER diagram.
- Architecture diagram.
- Workflow diagrams.
- Screenshots.
- Test report.
- Installation instructions.
- Demonstration guide.
- Viva questions and answers.

Verify reproducibility.

---

# 16. ACCEPTANCE CRITERIA

The project is complete only when:

- [ ] Four roles work correctly.
- [ ] Authentication works.
- [ ] Backend authorization works.
- [ ] Organizer event management works.
- [ ] Shift management works.
- [ ] Volunteer registration works.
- [ ] Duplicate registration is prevented.
- [ ] Capacity is enforced.
- [ ] Concurrent registration is handled safely.
- [ ] Scheduling conflicts are prevented.
- [ ] Withdrawal works.
- [ ] Personal schedules work.
- [ ] Attendance works.
- [ ] Announcements work.
- [ ] Audit history works.
- [ ] City-based discovery works.
- [ ] All Events mode works.
- [ ] City and venue are visible.
- [ ] Cross-city registration works.
- [ ] Filters do not affect existing registrations.
- [ ] Real-time updates work.
- [ ] WebSocket permissions work.
- [ ] Capacity reduction is handled safely.
- [ ] Responsive UI works.
- [ ] Automated tests pass.
- [ ] Documentation is complete.
- [ ] Application setup is reproducible.

Do not mark an item complete without implementation and verification evidence.

---

# 17. IMPORTANT POLICY DECISIONS

Do not silently invent business policies when requirements are unclear.

Identify decisions requiring approval, including:

- Whether volunteers can withdraw at any time or only before a deadline.
- Whether organizers manage only their own events or explicitly assigned events.
- Whether a preferred city should be saved to volunteer profiles.
- Whether attendance can be edited after being marked.
- Whether registration requires organizer approval or is automatically confirmed.

Document provisional decisions in `TECHNICAL_DECISIONS.md`.

Ask for clarification when a decision materially affects architecture or user workflows.

---

# 18. CLAUDE-SPECIFIC DEVELOPMENT INSTRUCTIONS

## 18.1 Use CLAUDE.md as the persistent project guide

Keep this document as the main project instruction file.

If the repository already has a CLAUDE.md, inspect it before changing it.

Do not replace useful existing instructions.

## 18.2 Use planning for major work

Before major architectural changes:

- Analyze the task.
- Identify dependencies.
- Identify affected files.
- Prepare an implementation plan.
- Explain risks.
- Identify tests.

Use Claude Code planning capabilities when available.

## 18.3 Work with the existing codebase

Do not assume all files need to be recreated.

Reuse existing working components where appropriate.

Prefer focused modifications over unnecessary rewrites.

## 18.4 Verify your work

After implementation:

- Run Django checks.
- Run migrations where appropriate.
- Run relevant automated tests.
- Inspect error output.
- Fix actual failures.
- Re-run affected tests.

Useful commands include:

```bash
python manage.py check
python manage.py makemigrations
python manage.py migrate
python manage.py test
python manage.py runserver
```

Use the commands appropriate to the existing environment.

Do not run destructive database operations without explicit approval.

## 18.5 Be transparent

Clearly distinguish:

- Implemented.
- Tested.
- Partially implemented.
- Not implemented.
- Blocked.

Never fabricate test results.

Never claim successful deployment unless deployment was actually performed and verified.

## 18.6 Manage context efficiently

For large tasks:

- Work on one feature at a time.
- Keep progress documentation updated.
- Summarize important decisions.
- Avoid repeatedly reading unrelated files.
- Maintain a clear list of pending tasks.
- Preserve architectural consistency across sessions.

---

# 19. FINAL INSTRUCTION

Your ultimate objective is to deliver a complete, functional, secure, responsive, and well-tested VolunteerConnect – Live Shift Planner application.

The application must satisfy:

- The original Cybernaut SRS.
- Functional requirements FR-01 through FR-09.
- The four user roles.
- All critical business rules.
- The mentor checkpoints.
- The evaluation rubric.

Do not deliver a superficial prototype.

Do not replace required backend features with frontend simulations.

Do not skip database validation.

Do not skip security.

Do not skip automated testing.

Do not claim completion without verification.

---

# 20. START HERE – PHASE 0 ONLY

Begin by inspecting the existing project workspace.

Provide a detailed report containing:

1. Current project structure.
2. Existing functionality.
3. Existing database and architecture.
4. Missing functionality compared with FR-01 to FR-09.
5. Existing bugs and technical risks.
6. Dependencies and environment requirements.
7. Files that need to be created or modified.
8. Recommended implementation plan.
9. Any decisions requiring clarification.

**Do not make major code changes yet.**

Wait for my approval before beginning implementation.

The first objective is to understand the existing project accurately, then build it systematically without breaking existing functionality.
