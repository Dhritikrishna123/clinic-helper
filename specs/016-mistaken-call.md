# M3-01 proposed mistaken-call confirmation

Draft for P05, D12, A10–A11, C05 and T15. The correction stays disabled until approval and verification. No endpoint or database change in this draft.

## When a call is mistaken

Only use this action if staff marked the wrong waiting patient as in consultation and care never began for that visit. Display the original reference, practitioner, branch, session, token or time and call time to the authorized participants. If care began or the facts are uncertain, keep the consultation active for resolution. Network loss, logout, delay, pause or abandonment cannot end it.

## Confirmation and correction

1. The assigned practitioner signs in with their linked doctor account, reviews the current visit and explicitly confirms that no consultation began. No receptionist proxy, owner checkbox or free-text assertion counts as confirmation. If the practitioner cannot authenticate, leave the case pending. A refusal changes no visit state.
2. Bind the server-side confirmation to the organization, branch, practitioner, confirming account, session, appointment, active call history ID and expected visit version. Use a short-lived, single-use record. Proposed lifetime is five minutes. Revoke on denial or grant loss. Expiry leaves the consultation active.
3. A separate active branch owner with fresh phishing-resistant MFA reviews the same call, confirms the structured reason CALL_ENTERED_IN_ERROR and submits a dedicated correction with expected version and idempotency key. Require distinct principals. Never trust a role or timestamp from the client.
4. Use the existing authorization, CSRF, receipt, lock ordering, retry and timeout rules. Recheck both principals, proof freshness, assignment, scope, active visit and version under the exclusive practitioner guard and session lock. Lock the visit before consuming proof. Record consumption, correction history, version increment, audit, outbox and receipt atomically. Restore CHECKED_IN with original serial, claim, payment state and arrival order. No automatic next call. A failed transaction must roll back proof consumption too.
5. A replay of the same intent returns its original result after authorization. Other use of consumed proof fails. If completion or a different call won first, require refresh. Do not silently replace the candidate. A pending confirmation never reserves the queue or releases its active visit.

## Acceptance before enabling

- Q01. Deny missing, expired, cross-branch, wrong-call, reused or self-approved proof, revoked roles, stale version and stale MFA. Verify unchanged visit, claim and queue and a redacted denial audit.
- Q02. Race completion, duplicate corrections and two branch callers for one practitioner on PostgreSQL. Require one winning transition per version, one active consultation at most, ordered queue and no cross-branch disclosure.
- Q03. Lose the response after commit and recover by the original key. Verify one proof consumption, history transition and event. Force rollback before commit and verify safe retry.
- Q04. Verify keyboard and phone review, explicit cancellation, refusal, a disconnected practitioner, pause and session expiry. Leave an interrupted actual consultation visible. Validate the disabled gate separately.
