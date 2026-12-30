# Clinic Desk

Clinic Desk helps outpatient clinics and pharmacies schedule visiting doctors. Receptionists book patients by time or token, doctors manage their assigned queues, and owners reconcile manually recorded fees across branches.

**Development status** · Staff workflows through M4 are implemented. Use synthetic data only. [M5 readiness checks](docs/TASKS.md) are still open. This repository has no production deployment or approval for real patient data.

[Local setup](docs/LOCAL_DEVELOPMENT.md) · [Documentation](docs/README.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)

## What staff can do

| Role | Typical workflow |
| --- | --- |
| Receptionist | Find or register a patient, book a visit, check in an arrival, move or cancel a booking and print a payment receipt. |
| Doctor | View assigned sessions, call the next patient, update delays and finish consultations. |
| Clinic owner | Manage staff and visiting hours, configure payment policies and doctor shares, approve refunds and review reports. |
| Platform operator | Review access requests and administer organizations through a separate portal. |

The app records payments and refunds handled outside the app. It does not move money. Public self-booking, automated reminders and prescription management are outside the current release.

## Run locally

Use PowerShell on Windows with Git, Python 3.12, Node.js 22, Docker Desktop running Linux containers, and Chrome or Edge. Run these commands from the repository root on a private development machine.

```powershell
py -3.12 -m venv backend/.venv
backend/.venv/Scripts/python.exe -m pip install -r backend/requirements.lock
backend/.venv/Scripts/python.exe -m pip install --no-deps -e ./backend
npm.cmd ci --prefix frontend
./scripts/dev-start.ps1
```

Open [the staff portal](http://localhost:3000/en) or [platform administration](http://localhost:3000/en/admin). For a first walkthrough, use `reception.sunrise` and the generated `DEMO_USER_PASSWORD` in `infra/.env.local`. Follow the [enrollment instructions](docs/LOCAL_DEVELOPMENT.md#sign-in). Never share a demo password or personal passkey.

Check [API readiness](http://127.0.0.1:8000/health/ready) if the app does not load. Run `./scripts/dev-stop.ps1` to stop the local stack and preserve its volumes.

## How a booking works

The Next.js frontend sends requests through the same-origin API proxy. FastAPI checks the active branch and role, then reserves inventory in PostgreSQL. A selected time is provisional until confirmation succeeds. If the response is lost, the desk checks the original operation before retrying.

- [Architecture](docs/ARCHITECTURE.md) and [repository layout](docs/PROJECT_STRUCTURE.md)
- [Booking concurrency](docs/CONCURRENCY.md) and [recovery](docs/FAILURE_RECOVERY.md)
- [HTTP API](docs/API.md) and [OpenAPI snapshot](contracts/openapi.json)
- [Verification results and limitations](docs/IMPLEMENTATION.md)
