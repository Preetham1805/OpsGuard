# OpsGuard

A full-stack infrastructure monitoring and incident management console. Register hosts, collect metrics, ingest structured application events, define alert rules, and manage incidents from a single dashboard.

## Features

- Overview with event volume, severity breakdown, active incidents, error rate, and recent host activity.
- Host registration and CPU, memory, and disk utilization reporting.
- Searchable, paginated event logs with severity and host filters.
- Configurable rules using an exact severity, optional message substring, event threshold, and time window.
- Automatic incident creation and deduplication, acknowledgment, resolution, and status history.
- Fictional sample environment, synthetic event generator, and optional real local system metric collector.
- JSON REST API, normalized SQLite schema, foreign keys, indexes, database triggers, SQL view, and automated tests.

## Architecture

Browser (HTML, CSS, JavaScript) → Flask REST API → SQLite

The frontend uses native JavaScript and requires no Node.js runtime or JavaScript package installation. SQLite is included with Python. The optional collector uses psutil.

## Setup

Requirements: Python 3.10 or newer and pip.

Extract the ZIP. Open a terminal inside the extracted `OpsGuard` folder.

### Windows (PowerShell)

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m flask --app app seed-demo
python app.py
```

If PowerShell blocks activation, avoid changing system policy. Use the virtual environment interpreter directly:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m flask --app app seed-demo
.\.venv\Scripts\python.exe app.py
```

### macOS or Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m flask --app app seed-demo
python app.py
```

Open **http://127.0.0.1:5000** in your browser. Keep the terminal running. Press Ctrl+C to stop the server.

The SQLite database is created automatically at `instance/opsguard.sqlite3`. All changes persist between runs. The demo command only seeds a database with no registered hosts. If you skip the command, the overview has a Load demo data button. The sample IP addresses are reserved for documentation. Events are fictional.

Use the `PORT` environment variable to change the development server port. Use `OPSGUARD_DB` to choose another database file. To reset demo data, stop the application and move the database file to a backup location before restarting and seeding again.

## Try a complete incident workflow

1. Open **Alert rules** and create a rule named Test timeout with severity ERROR, message text "timeout", threshold 2, and a 10-minute window.
2. Open **Event logs** and click Ingest event. Select a host, set the severity to ERROR, source to test, and message to "Request timeout".
3. Submit the same event again on the same host.
4. Open **Incidents**. The new incident appears as open.
5. Acknowledge, resolve, and then inspect its History.
6. Open **Hosts** to register another host or record metrics manually.

The dashboard and hosts page refresh every 30 seconds while visible; the Refresh button updates any page immediately.

A host is marked online if it has reported a log or metric within the last 15 minutes. This is a freshness indicator, not a network probe. The sample environment starts with four hosts, a rolling day of synthetic logs, metric samples, and two active incidents.

## Generate simulated log traffic

With the server running and a host registered, open a second terminal in the project directory. Activate the same virtual environment as before, then run:

```bash
python scripts/demo_events.py --count 20 --interval 1
```

This sends fictional log events through the real API. Each synthetic message is prefixed with "[synthetic]". Add `--host-id 2` to target a specific registered host. Host IDs are shown on the Hosts page. Use `--base-url http://127.0.0.1:5000` to configure the local server address. Use Refresh to view updates.

## Optional: collect real local system metrics

This collector reports only CPU, memory, and filesystem usage percentages from the computer running the script. It does not read or transmit system logs, usernames, or process lists.

1. Register a host for your computer on the Hosts page. Note the host ID.
2. In a second terminal with your virtual environment activated, install the optional dependency and run a single sample.

```bash
python -m pip install -r requirements-agent.txt
python scripts/collect_metrics.py --host-id 5 --once
```

Replace 5 with your host ID. To keep collecting approximately every 15 seconds, omit `--once`:

```bash
python scripts/collect_metrics.py --host-id 5 --interval 15
```

The collector defaults to the local server and root filesystem. Set `--path` to monitor a different filesystem. Stop with Ctrl+C.

## Tests

```bash
python -m unittest discover -s tests -v
```

The tests use temporary databases, so your local data remains untouched. They cover rule evaluation, time windows, host separation, duplicate incident prevention, rule enable/disable, incident history, filtering, pagination, input validation, and database integrity.

## Project structure

```text
OpsGuard/
├── app.py
├── requirements.txt
├── requirements-agent.txt
├── README.md
├── .gitignore
├── opsguard/
│   ├── __init__.py       # App factory and API routes
│   ├── db.py             # Database connection and timestamp helpers
│   ├── schema.sql        # Tables, indexes, triggers, SQL view
│   ├── services.py       # Validation, event ingestion, rule engine, seeding
│   ├── templates/
│   │   └── index.html
│   └── static/
│       ├── app.js
│       └── styles.css
├── scripts/
│   ├── client.py
│   ├── demo_events.py
│   └── collect_metrics.py
├── tests/
│   └── test_app.py
└── docs/
    ├── API.md
    ├── DATABASE.md
    └── example_queries.sql
```

## Design decisions and limitations

- This is a local development MVP, not a production monitoring service. The server binds to loopback and the API is intentionally unauthenticated. Do not expose it to a network or enter sensitive production events.
- Rules evaluate new logs only, against recent matching logs for the same host. They match an exact severity and optional case-insensitive literal substring. They do not evaluate metrics or historical data retroactively.
- When a rule reaches its threshold, one active incident per host/rule is maintained. Matching future events update the active incident. After resolution, another qualifying event may create a new incident even if some qualifying events occurred before resolution.
- Timestamps are stored as UTC text, shown in browser local time, and assigned by the server when events arrive. The hourly chart displays the current hour plus the preceding 23 hourly buckets; the KPI counters use a rolling 24-hour window.
- Storage is SQLite and grows as logs arrive. No retention policy, authentication, notification integrations, or distributed collection is included yet.
- Sample alert rules are log-based. The optional local metric collector records real metric samples without evaluating resource thresholds.
- The current event list uses offset pagination. Incidents show the latest 250, prioritized by active status. A production version should add cursor pagination, authenticated ingestion, role-based access, HTTPS, storage retention, background workers, and external notifications.

## Suggested next steps

1. Add login and role-based permissions.
2. Add CPU and memory threshold rules.
3. Add incident assignment and comments.
4. Add email or webhook notifications.
5. Add deployment infrastructure and PostgreSQL support.
6. Add retention and export controls.

Read `docs/API.md` for endpoint examples and `docs/DATABASE.md` for the relational design.
