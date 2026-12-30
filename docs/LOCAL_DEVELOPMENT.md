# Local development

Follow the [first-time installation steps](../README.md#run-locally) before using these scripts. Run PowerShell at the repository root. The launcher requires the Python virtual environment and the frontend dependencies to render the Keycloak login theme. It creates missing environment files, migrates the development database and seeds synthetic data. Existing environment files are preserved.

## Local services

- **PostgreSQL 16.6** (`clinic_dev` on `127.0.0.1:5432`, separate from `clinic_test` on `127.0.0.1:5433`)
- **Keycloak 26.8.4** (`http://localhost:8080`, isolated realms `clinic-local` and `platform-local`)
- **FastAPI backend** (`http://127.0.0.1:8000`, `--no-access-log`)
- **Next.js frontend** (`http://localhost:3000/en`, same-origin proxy to `/api/v1/*`)

> **Important:** All accounts, patients, and secrets in this setup are **strictly synthetic and local-development-only**. Never deploy these realm templates or scripts to staging/production.

## URLs

| Service | URL |
|---|---|
| [Platform administration](http://localhost:3000/en/admin) | `http://localhost:3000/en/admin` |
| Clinic staff app | `http://localhost:3000/en` |
| Backend readiness | `http://127.0.0.1:8000/health/ready` |
| Keycloak clinic realm discovery | `http://localhost:8080/realms/clinic-local/.well-known/openid-configuration` |
| Keycloak platform realm discovery | `http://localhost:8080/realms/platform-local/.well-known/openid-configuration` |
| Keycloak admin console | `http://localhost:8080/admin` (credentials in gitignored `infra/.env.local`) |

## Commands (PowerShell from repository root)

| Action | Command |
|---|---|
| Start everything (secrets, Docker, migrations, seed, API, UI) | `.\scripts\dev-start.ps1` |
| Start infra + migrations + seed only | `.\scripts\dev-start.ps1 -SkipAppServers` |
| Stop app servers & containers (preserves volumes/data) | `.\scripts\dev-stop.ps1` |
| Idempotent reseed of `clinic_dev` (no duplicates) | `.\scripts\dev-reseed.ps1` |
| Reset `clinic_dev` data only and reseed | `.\scripts\dev-reset.ps1 -ConfirmReset` |

## First walkthrough

1. Sign in as reception using the instructions below. Choose a doctor with available times. If today's visits have ended, select the next day.
2. Select **Book** and search for a synthetic patient. Confirm the name and birth year before choosing a time or token.
3. Confirm the booking. Open **Queue** for today or **Appointments** for a future date to review the visit.
4. Open **Patients**, find that same patient and choose **View visits**. Verify the appointment matches the date and doctor.

If startup fails, check Docker Desktop, then the local ports and ignored logs in `.dev-logs/`. Do not post raw logs. Use the stop script before restarting. Resetting the database destroys local records and is unnecessary for a normal restart.

## Synthetic demo accounts

The generated password for all local demo users is stored in your gitignored **`infra/.env.local`** under `DEMO_USER_PASSWORD`. Never commit `.env.local` or `backend/.env`.

| Realm | Sign-in button | Username | Role & scope |
|---|---|---|---|
| `platform-local` | Platform sign in | `op.local` | Active platform operator (`phishing_resistant` ACR) |
| `clinic-local` | Staff sign in | `owner.sunrise` | Owner of Sunrise Main Desk + Sunrise North Annexe |
| `clinic-local` | Staff sign in | `owner.harbor` | Owner of Harbor East Clinic + Harbor West Clinic |
| `clinic-local` | Staff sign in | `reception.sunrise` | Receptionist at Sunrise Main Desk |
| `clinic-local` | Staff sign in | `reception.harbor` | Receptionist at Harbor East Clinic |
| `clinic-local` | Staff sign in | `doctor.01` | Visiting doctor (**Dr. Asha Rao**), engaged at both Sunrise Main & Harbor East (non-overlapping sessions) |
| `clinic-local` | Staff sign in | `doctor.02`..`doctor.06` | Verified doctors at Sunrise Care Clinic |
| `clinic-local` | Staff sign in | `doctor.07`..`doctor.10` | Verified doctors at Harbor Pharmacy Clinic |

## Sign in

Use http://localhost:3000/en in a WebAuthn-capable browser. Keep the localhost hostname throughout. The clinic and platform realms have separate credentials. Platform administrators start at http://localhost:3000/en/admin. Public registration is available only in the clinic portal.

| Account | First time | Later |
|---|---|---|
| Owner or platform operator | Choose the password option, enter the local password and name the passkey. Use device verification to register. | Choose **Sign in with passkey** directly or use the password option and verify with your passkey. |
| Doctor or receptionist | Choose the password option, enter the password and scan the QR code in a personal authenticator app. Enter the current code and name the device. | Sign in with a fresh code, or add a personal passkey using **Need help signing in?** then **Set up a staff passkey**. Verify the password and authenticator code before registration. |

New enrollment alone cannot open a clinic session. If prompted, return to sign in. Use a fresh code after setting up an authenticator. For direct login, select the passkey in the browser or system dialog. Keep personal keys off shared reception computers. No password-only recovery. The device label is an inline field, so the browser never needs a JavaScript prompt. Use Chrome or Edge if an embedded webview cannot run the OS passkey ceremony.

The launch script uses the persistent local Keycloak volume. Old volumes remain available but keys from earlier realms require new enrollment. Local passwords are shared for demo bootstrap only. Anyone with the password could claim an unenrolled demo account. Use synthetic data on a private machine.

The script prepares the Keycloak theme using the pinned distribution, frontend fonts and practice.svg before startup. Editable files are under infra/keycloak/theme and scripts/render-login.py. Generated files are ignored. Login method scopes request a flow only. Signed execution evidence determines strength. Production D17 and the generic provider sign-in remain separate.

Start and stop verify process identity. Servers bind to IPv4 loopback. Close any conflicting applications manually. The legacy Keycloak volume is preserved. Upgrading or switching identity stores invalidates local sessions.

## Joining a workspace

Create a local account and configure your authenticator. Sign in again if prompted. Use synthetic details only. Registration grants no clinic role. Share your account ID privately with a clinic owner for an invitation or request a clinic or doctor profile. An operator reviews requests in the admin portal. Deliver invitations privately to the intended account. A doctor profile still needs a branch invitation.

New owners should add a staff passkey and sign in directly with it before accepting ownership. Continue using direct passkey sign-in for promoted accounts. A single authorized branch opens automatically. For multiple branches the last authorized branch appears first. Use Account to manage sign-in, revoke other sessions or leave a branch. Appoint a successor before leaving as sole owner.

The local workspace realm uses a fresh persistent volume. Previous volumes remain separate. For lost authenticators use the assisted recovery policy in D19. This demo has no recovery delivery service or self-service device removal.

## Platform and larger demo population

Sign in as `op.local` through the admin portal. Choose Overview to search organizations, review counts or pause appointment access for all branches of a clinic. Use New clinic for manual provisioning, Requests for submitted applications and Verification for the practitioner directory. Check identity and registration before changing a doctor's status. Security lists active clinic accounts by opaque ID and the latest 25 platform events. End sessions only after checking the full account ID. Affected users can authenticate again. Administrative changes require a recent passkey login. If prompted, sign out and sign back in.

M1.7 supplies 10 organizations, 20 branches, 50 verified doctors, 30 reception accounts and 2,000 synthetic patients. Additional staff are database fixtures. Only the Keycloak accounts listed above have interactive demo sign-ins. Each branch starts with 100 patients. Search for Demo or a local reference like `PT-SM0015`. The visiting doctor still works across organizations. Session counts change as the calendar advances. Open **Patients → View visits** to see up to 20 visits for a selected patient at the active branch. Fresh patients have no history until a booking is made.

The seeder runs inside one transaction on clinic_dev. Existing fixture IDs are preserved. A first-run audit marker guards the local superadmin grants. Reseeding preserves revoked grants and paused features. The larger seed has no automatic data downgrade. Preserve a snapshot before adopting it on any non-disposable local database.

## Live verification

Run `.\scripts\dev-test-live.ps1` with Docker Desktop and Chrome on a private development machine. This restarts services and signs out demo sessions. Chromium virtual WebAuthn devices enroll in ephemeral Keycloak storage. The script restores persistent Keycloak afterwards. It expires one operator session and increments the Sunrise receptionist membership revocation epoch in clinic_dev. Verify hardware separately.

## M2-02 contention and rollback checks

Run `./scripts/test-booking.ps1` from the repository root in PowerShell with Docker Desktop running and the backend virtual environment installed. This starts a temporary PostgreSQL 16.6 primary on a randomly assigned loopback port, migrates an empty clinic_test database and stops only that temporary container on exit. It does not use clinic_dev or Keycloak. Runtime requests pass through a real Uvicorn HTTP listener and restricted clinic_app connections with seeded test login sessions and CSRF proofs. The client releases 100 concurrent jobs in each race. A server semaphore admits eight booking writers per process to leave room for other requests. Database constraints and transaction guards remain authoritative across processes.

The disposable instance uses deadlock_timeout=75ms so PostgreSQL detects the test-only circular wait before the normal 400ms application lock timeout. Shared test PostgreSQL may instead report 55P03. Only the disposable command requires 40P01. Look for T01 response counts, maximum API elapsed time, transaction attempts and final pytest totals. Client batch time includes client startup and network queuing. A total batch duration is not a single API request duration.

## M2-03 returning patients

On the local receptionist schedule, choose tomorrow at Sunrise Main and press Book on a session. Search for 9000083001 to see two synthetic patients, or PT-SM0003 for one. Verify the reference and year before selecting. Choose a time for slot sessions. A token number is assigned only at confirmation. Walk-in is the default and can be changed to Phone. Confirming on the ordinary stack creates a lasting demo appointment.

For a repeatable run use `./scripts/dev-test-live.ps1 -Booking` on a sole-user development instance with Chrome and Docker. It restarts the local app, invalidates local logins and uses dev-mem Keycloak and a temporary PostgreSQL database. It checks that the login reached that database before booking. Cleanup stops the temporary container and restarts the normal stack. Sign in again afterward. If interrupted, run `./scripts/dev-start.ps1` with the normal dev-file configuration.

B05 measures from Book on the loaded day until visible confirmation. It includes 150 ms per character, 600 ms before typing, 1100 ms for patient choice, 900 ms for slot choice when applicable and 1500 ms for review. It excludes login and day navigation. The third booking drops a committed response and checks recovery against the original appointment ID and database count. A fourth booking cancels before recovering the lost response and verifies the cancelled reference and appointment count. For fixture-only coverage run `npm run test:e2e -- booking.spec.ts pagination.spec.ts` from frontend with the app running and LOCAL_CHROME=1.

## M3-01 queue

Run the normal local start script to apply 0013_queue. In Schedule, book a synthetic patient and open Queue for that session. Use Check in and review the name. Call next requires desk staff to acknowledge the doctor's instruction. Only the assigned doctor or authorized desk can complete the consultation. The delay changes the estimate only. Try switching accounts to verify doctor-only scope. The doctor can see their own assigned queue and cannot mark arrivals or no-shows.

The isolated `./scripts/dev-test-live.ps1 -Booking` test continues with the slot booking, drops a successful check-in response, retries the same request, calls the checked-in patient, completes the visit and updates the delay. These tests use synthetic data. Never use the disposable live test on a shared stack. The migration downgrade intentionally fails if progress or outbox records cannot be represented on 0012. Keep the schema and roll forward in that case.

## M3-02 verification

From the repository root run `./scripts/test-booking.ps1` with Docker available. This creates disposable PostgreSQL, applies migrations and exercises the HTTP races. The test-only lock cycle after source release requires PostgreSQL 40P01 and verifies committed claims, receipts, history and outbox after retry. Never install the injector on an application server.

Run `./scripts/dev-test-live.ps1 -Booking` on the synthetic local stack for Keycloak login, booking, arrival, move and cancellation. It temporarily switches local services to fixtures and restores them afterward. Sign in again afterward. Browser fixtures in frontend/e2e/changes.spec.ts cover recovery, keyboard and phone layouts independently.

## M3-03 staff handoff

The -Booking live scenario uses a second isolated browser context for the visiting doctor. Reception signs in using OTP and checks in a synthetic patient. The assigned doctor uses a virtual passkey, selects Sunrise and calls and completes the same visit. Reception observes the completion by polling. No real authenticator is required for the automated run.

For keyboard checks start on Schedule. Tab to Queue and press Enter. The close control receives focus. Tab to the permitted action, press Enter to review, Escape to dismiss or Tab to the confirmation and press Enter. Wait for the updated status before Escape returns to the schedule. Queue reads refresh while visible. The new W03 fixture checks focus and denial during that refresh.

## M4 · Manual desk payments

Use synthetic visits and simulated external attestations only. Owners can configure Payments → Settings. Pick a clinic default, override individual branch fields or select an engagement under Doctor’s share. Reauthenticate for a fresh owner session if step-up is required. For a ₹500 visit, a 70% doctor share allocates ₹350 on the later of collection and completion.

Select **Queue → Collect payment** or open **Payments** on the visit date. Owners choose the Desk tab. Verify receipt before recording. Requests require a reason. If evidence is enabled include a synthetic reference such as REF-1234. Owner approval and claiming precede one manual handover. Never repeat uncertain handovers. Freeze and reconcile first. A confirmed prior return is the only reason to resume. The owner Report uses posting day for money and service day for visits. No gateway, payout or settlement sign-off.

The disposable -Booking smoke now runs the M4 cash and refund path with separate reception and owner contexts. Backend tests/security/test_finance.py and test_postings.py require the isolated clinic_test database. Migration 0015 refuses rollback with preserved policy, ledger or booked terms. Roll forward on populated environments.
