# M3-03 · Staff workflows · P05, A10–13, A16

W01-Desk. Schedule and queue retain branch, date, session, service order and status. Reception can book and manage arrivals and changes under 017 and 018. Desk call requires explicit doctor instruction acknowledgement. Completion requires review under 017. Owners alone control session status. No payments or correction.

W02-Doctor. Show assigned sessions and a focused queue with counts, next waiting and active visit, call, completion and delay. No desk, patient directory, financial or session management controls. Enforce verified active assignment and linked account at read and write. Exercise wrong doctor, role changes and direct request denial without patient leakage.

W03-Focus. Keyboard alone opens queue, reviews and confirms, dismisses with Escape when safe and returns focus to trigger. Announce refreshed service state without polling focus theft. Disable stale and offline writes, clear on access loss. Preserve same-key recovery and A16 booking. Check phone, tablet and desktop light and dark using design/DESIGN, long names, 44px actions and no overflow.

Acceptance. Exercise reception check-in through doctor call and completion using real PostgreSQL HTTP and separate role credentials. Browser fixtures must drive both roles by keyboard and verify hidden forbidden actions, focus, scope loss and responsive presentation. Add delayMinutes to the existing desk response and require the active branch for schedule and team reads as for availability. No new grants, migrations or lock changes planned.

Revision 023. See [reception follow-up](../specs/023-reception-followup.md) for R1–R5. Explicit staff activity can renew idle time without treating polling as activity. Branch visit history and desk receipts use existing role boundaries.
