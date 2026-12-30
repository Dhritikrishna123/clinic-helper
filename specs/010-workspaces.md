# M1.5 · Joining and using Clinic Desk

D23 builds on 007 and 009. Keep the provider responsible for credentials and the API responsible for grants. Local demo only. No payments, patient portal, outbound delivery or booking writes.

1. W01. /en is the shared staff portal. /en/admin enters the separate platform realm. Keep the provider, app and onboarding styling consistent across phone and desktop. No role selection can grant access.
2. W02. Local clinic registration starts at Keycloak. No public platform registration. New accounts get no grants. A signed-in user can submit clinic and professional details for review. Real operators review and provision or verify through existing protected operations. One application per account and kind, visible only to applicant and active operators, audited writes. A request does not confer ownership, verification or membership.
   W02b. Create additional branches from the owner team screen after fresh passkey authentication. Require ownership of every active branch. Serialize on the organization, enforce a unique normalized code, grant only the creator access in the same transaction and audit. Test a duplicate code and a non-owner denial. Use weekly doctor templates for visiting hours.
3. W03. Share an account identifier privately. Accept or decline only a pending unexpired invitation bound to the current account. Never persist a raw token in browser storage. Keep owner revocation and verified successor rules. Leave a branch explicitly. A sole owner must first appoint a successor. No silent reassignment.
4. W04. Offer passkey or password on entry. Let the provider enforce the correct second factor after credentials. No password-only session. Explain assisted recovery via two independent reviewers under D19. Do not issue reset links to unverified contact details or grant access by phone.
5. W05. Auto-select a single branch through the protected selection endpoint. For several, highlight the most recent authorized workspace, revalidating against the live branch list. Do not persist a patient, organization name, token or grant in local storage. Rotate scope on switches. A rejected selection must not loop.
6. W06. Role-specific daily landing views and navigation. Owner onboarding checklist uses real data. Reception focuses on patient lookup and sessions. Doctor sees assigned work only. No placeholder revenue, queue or booking metrics. Platform review is separate.
7. W07. Show session activity without session secrets. Allow revocation of another session for the same account and realm. Device setup and credential changes use Keycloak. Require fresh authentication. Lost-device recovery follows D19.
8. W08. Lock or switch user clears private state across tabs, prevents stale restoration and invokes server logout. Display failure when logout is unconfirmed. Retain two-minute idle lock. No remembered credentials on shared workstations.

## Verification

Exercise registration, non-member onboarding, review isolation, single and multiple workspaces, revoked access, session ownership, denial paths, responsive layouts, keyboard login, live role authentication and existing tests. Record omissions explicitly. Use only disposable identities in live automation. Rehearse schema changes on clinic_test. Keep previous volumes. Do not start M2.
