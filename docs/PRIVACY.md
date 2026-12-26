# Patient privacy and data lifecycle

Revision 0.2 · P03, P07, P08. Product controls for the desk pilot. This document does not establish legal compliance. Before real use confirm jurisdiction, controller and processor duties, approved purposes, lawfully permitted processing, disclosure and incident obligations with qualified reviewers.

## V01 · Minimum necessary data

| Data | Purpose and visibility | Exclusions |
|---|---|---|
| Patient name, local reference, optional birth year | Disambiguate at assigned desk and own doctor visit | No identity document, full date of birth or diagnosis by default |
| Phone or no-phone reason code | Reach patient for requested booking | Mask in search. Reveal with permission and audit. No marketing reuse. |
| Session, visit, serial and status | Manage arrivals and administrative history | No symptoms, clinical notes or public named queue |
| Amount, method, collector and receipt | Reconcile desk fees | No card data, payment credentials or unneeded bank details |
| Security and operation records | Accountability and duplicate prevention | No raw body, secret, phone, full search phrase or patient name in logs |

Use approved codes for absence, cancellation and exceptions. No unrestricted clinical text boxes. Treat opaque patient references as sensitive. Keep direct identifiers out of routes, analytics, notifications and error text. Use opaque resource IDs only where needed, with route-template logging. No third-party tracking or externally hosted scripts on sensitive screens.

## V02 · People and permissions

Show a purpose notice before collection and record notice revision. Capture specific opt-in where required by the approved process. Keep contact preference separate from authorization to book. A phone used by a household must not reveal who else visited. Desk staff verify the person using approved low-disclosure checks before sharing details or rescheduling by phone. If uncertain, refer to supervised verification. Never read out matching relatives.

Do not infer guardianship. Before delegated booking or access for minors define verification, scope, validity, transition at age threshold, revocation and dispute handling. Until approved, disable digital delegated access. Recheck authority at hold confirmation and before communications. Do not transfer a patient's historical record to another tenant because a doctor changes practice.

## V03 · Retention and correction

Before launch the privacy lead and business owner must approve a register of categories, purpose, jurisdiction, retention trigger, minimum and maximum duration, legal holds, deletion owner and backup expiry. Include patient links, audit logs, financial records, operation receipts, inactive accounts, event payloads, provider copies and exports. Missing approved schedule blocks production. F01 is an engineering replay window and requires privacy review.

Use verified requests for access, correction, deletion or restriction. Log case ID, reviewer, scope, outcome and rationale. Restrict disputed records pending review. Do not automatically merge duplicates or erase financial history. Handle corrections with attributable additions, preserve required history and remove unnecessary identifiers where approved. Export only through a separately authorized process with recipient verification and expiring access. Default export disabled.

Deletion jobs must honor legal holds, run scoped dry counts, remove authorized copies and derived caches, notify contracted processors as applicable, verify completion and retain minimal evidence. Expire backup copies per approved schedule. Restore under isolation and reapply suppression and deletion records before release. On tenant exit revoke staff access and integrations immediately, then apply approved return and retention terms.

## V04 · Privacy incidents

Treat misdirected reminders, shoulder-visible queues, unmasked search results, support screenshots and cross-branch access as reportable internal events. Stop further disclosure, preserve restricted evidence, identify recipients, scope and timeline, and route to the incident lead. Record jurisdiction-specific deadlines and notification decisions in the approved response plan. Conduct a synthetic tabletop exercise before pilot.