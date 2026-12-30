# M2-03 independent model review

Gemini Hydrogen Medium reviewed the desk UI and tests. Gemini Neon Medium reviewed the reservation and lookup boundary through agy. Both were read-only source reviews. No tests were run in this pass. The Neon report was partially truncated, so this is a triage record, not exhaustive sign-off.

## Checks against the implementation

- B03. The enclosing Workspace key in frontend/app/[locale]/desk.tsx includes account, scope version, role and branch. refreshAccess clears the desk before reloading. The reported persistent dialog and cross-branch patient exposure are unsupported by that code. The unresolved storage marker is boolean only and should survive loss of intent.
- B04. Busy and in-progress errors throw before receipt parsing. They are not stored 409 receipts. Keep same-key recovery. Add explicit coverage of busy lookup, expiration, role downgrade and switching between two authorized branches.
- B02. Pagination replaces the previous matches. Repeating search works, but a Previous action would reduce unnecessary searches.
- B04. Review what staff see if another operator cancels a visit between a lost create response and replay. reservations.project deliberately returns the historical creation status. The panel currently says Booking confirmed. Preserve immutable replay and distinguish historical acknowledgement from current status in the UI. Add a cancellation-before-recovery test before sign-off.

## Follow-up verification

B06 restores previous search pages from memory. The first Chrome run exposed a render timing issue with focus. Moving focus after React commits resolved it. B07 returns a current status snapshot alongside the immutable command result. B08 checks active branch before returning availability. Busy, in-progress and expired lookup, lock during submit, loss of reception privilege and two granted branches have regression coverage. See IMPLEMENTATION.md for results and scope.

Carbon's full follow-up review timed out. Hydrogen found no blocker in selected B06/B07 code excerpts. Hydrogen also contributed B06, so this limited check does not constitute independent approval of the full changes.

## Independent closure

Helium identified a stale-scope 404 that could clear the in-memory booking during same-key replay. Non-lookup 404 now aborts the panel and refreshes access without clearing the unresolved marker. A lookup miss remains uncertain. The B08 same-key stale-scope browser regression passed and Helium rechecked the fix. A live test separately verified PHONE recovery. No remaining blocker reported on the follow-up.
