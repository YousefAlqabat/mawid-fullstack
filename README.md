# MAWID · موعد

**An Arabic appointment scheduler for a single clinic, training center, or service team.** Customers choose a service and a time. Staff confirm bookings and manage their week. The server checks both calendars before saving each appointment.

[الدليل بالعربية](docs/guide-ar.md) · [Run locally](#run-locally) · [Try a booking](#try-a-booking) · [API and tests](#api-and-tests)

![The Arabic administrator dashboard with upcoming appointments, booking statuses, and the next appointment](docs/screenshots/dashboard.png)

**Python 3.10+** · FastAPI · SQLite · Vanilla JavaScript · HTML and CSS · Right-to-left layout

## Try a booking

[Start the server](#run-locally) and keep the sample services enabled. Use a regular browser window and a private one to see both sides of the same booking.

1. **Customer** — Select **إنشاء حساب**, register with a test address and a password of at least 12 characters, then choose **حجز جديد**. Pick a service, staff member, and available time. The request starts as **بانتظار التأكيد** (pending).
2. **Administrator** — In the other window, select **دخول**. Sign in with the first-run credentials, open **المواعيد**, and click **تأكيد** on the request.
3. **Customer** — Open **الإشعارات** to see the confirmation. Rescheduling a future booking sends it back for approval. Cancelling it frees the time for another customer.

| Service catalog | Appointment form | Weekly calendar |
| --- | --- | --- |
| [![Home page showing services and prices](docs/screenshots/home.png)](docs/screenshots/home.png) | [![Choosing a staff member and an available time](docs/screenshots/booking.png)](docs/screenshots/booking.png) | [![Weekly schedule in the organization’s time zone](docs/screenshots/calendar.png)](docs/screenshots/calendar.png) |

Screenshots use sample records. A fresh database starts with four services, three staff members, and no appointments.

## Run locally

Open a terminal in the folder containing [run.py](run.py). Install Python 3.10 or later with pip, then use the commands for your system.

**Windows PowerShell**

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py
```

**macOS or Linux**

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python run.py
```

Open [the application](http://127.0.0.1:8000) in your browser. FastAPI serves the interface and the API on the same port.

On first launch, the server creates `data/mawid.sqlite3` and prints a generated password for `admin@mawid.local` in the terminal. Store the password privately and change it under **حسابي**. To use a staff account, set a password for a sample employee under **الموظفون** and check their service assignments.

## How scheduling works

- **Availability.** The server lists start times at 15-minute intervals. It checks the service duration, assigned staff, opening hours, and a 365-day booking window in the organization’s time zone.
- **Conflicts.** A write transaction checks the employee and the customer for overlaps before inserting or moving an appointment. A 09:00–09:45 booking blocks a 09:30 start for either person. The next appointment can begin at 09:45.
- **Roles.** Customers see their own bookings. Staff manage their assigned appointments and associated customers. Administrators manage schedules, services, staff, and the booking audit log.
- **Reminders.** A worker checks upcoming appointments every minute while the server runs. Users see in-app notifications on navigation or refresh. Email delivery is optional.
- **Reporting.** The dashboard groups appointments by status. The appointment list supports search, status filtering, and CSV export of the user’s appointment data.

## API and tests

Open [interactive API docs](http://127.0.0.1:8000/docs) or check [service health](http://127.0.0.1:8000/api/health) while the app runs.

| Task | Endpoint |
| --- | --- |
| Read services, staff, and assignments | `GET /api/catalog` |
| Find times by service, employee, and date | `GET /api/slots?service_id=1&staff_id=2&day=YYYY-MM-DD` |
| Request a booking | `POST /api/appointments` |
| Reschedule | `PUT /api/appointments/{aid}` |
| Confirm, complete, or cancel | `PATCH /api/appointments/{aid}/status` |

With the virtual environment active, run the integration tests against temporary SQLite databases. Activate it with `.\.venv\Scripts\Activate.ps1` on Windows or `source .venv/bin/activate` in Bash. You can also use the full Python path from the startup commands.

```sh
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
```

The [booking flow test](tests/test_api.py) covers registration, sessions, role permissions, conflicting requests, confirmation, rescheduling, cancellation, notifications, and persistence. The [scheduling tests](tests/test_scheduling.py) submit two requests for the same slot at the same time, check the exact end of a booking, and verify that repeated scans send one reminder per customer and appointment.

## Project files

| Path | Responsibility |
| --- | --- |
| [frontend/](frontend/) | Arabic interface, forms, calendar, and dashboard |
| [backend/app.py](backend/app.py) | FastAPI routes, session handling, booking rules, and reminder worker |
| [backend/schema.sql](backend/schema.sql) | SQLite tables, relationships, and indexes |
| [tests/](tests/) | Booking integration test |

## Configuration and scope

The local demo uses one organization and one shared opening schedule. It supports in-app notifications and optional SMTP email. Payments, SMS, and multi-branch scheduling are outside this version.

Configure the process environment before starting the server. No external email service is needed for the demo.

| Variable | Purpose |
| --- | --- |
| `MAWID_DB` | Override the database file path. |
| `MAWID_ADMIN_EMAIL`, `MAWID_ADMIN_PASSWORD` | Set the first administrator’s credentials on an empty database. Use at least 12 characters for the password. |
| `MAWID_SEED_DEMO` | Set to `0` before the first launch to skip sample staff and services. |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_FROM`, `SMTP_USER`, `SMTP_PASSWORD` | Enable optional email through a STARTTLS provider. Leave `SMTP_HOST` unset for local testing. |

Use fictional data for demonstrations. Keep databases, exports, credentials, and terminal screenshots containing passwords out of version control. Review access controls, HTTPS, backups, and data handling before any use with real customer records.

[More configuration details in Arabic](docs/guide-ar.md) · [Yousef Alqabat](https://github.com/YousefAlqabat)
