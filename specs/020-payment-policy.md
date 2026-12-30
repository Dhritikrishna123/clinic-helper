# M4 · P06 configurable desk payments

Working contract for A14, T17, I04 and F04. Manual recording and configurable timing, commission and refunds are requested. The defaults below beyond pre-consultation timing are proposals. Synthetic development only. No gateway, automatic transfer, invoice, patient wallet or payout.

## Policy and rollout

Owner settings show inherited values, effective date, affected branch and a worked fee example before save. Clinic defaults apply unless a branch overrides a field. Doctor compensation alone can override the branch for a specific engagement. An explicit zero is not inheritance. Reset removes an override. Scope every read and change to the authorized tenant. Owner changes require fresh MFA, expected policy revision, audit of actor and old/new values and an idempotency key. Reject stale saves.

Version policies immutably. Snapshot effective terms with the booked fee on creation. A replacement gets a new quote and current terms, shown before confirmation. Existing bookings at migration retain optional collection and no commission unless explicitly migrated under a reviewed plan. Recheck live access and active collection methods on every write. Disabling a method never hides history or prevents reversal. Retain a recovery path for every outstanding obligation. No retroactive recalculation.

## P1 · Collection

Manual CASH and externally verified UPI enabled by default. Require at least one method when recording is on. Recording off hides new collection prompts and excludes new bookings from tracked receivables. Continue to resolve previously tracked visits. Card recording is deferred. Never collect payment credentials.

Default BEFORE_CONSULTATION prompts reception at check-in and flags unpaid visits before call. AFTER_CONSULTATION prompts when completed. FLEXIBLE allows collection at either point. Timing controls the prompt. In all three modes allow verified early or late receipts on eligible visits under S3. Default enforcement is a reminder. Optional strict prepayment requires a separate reviewed exception path before enabling it. Never silently skip the queue head or block recording completed care. Doctor UI has no money controls or amounts.

Show exact fee, method, acknowledgement and separate visit/payment status. Zero fee needs no payment. One full collection per visit in INR paise. A lost reply requires lookup and same-key recovery before asking for money again. No partial or excess receipts.

## P2 · Refunds and corrections

Default reception requests, owner approves or rejects with reason, owner records return after verification. Optional owner-only initiation. Default return via original method. Optional owner-approved alternative among supported methods with a recorded explanation. Require owner step-up within five minutes for approval and posting. No self-service patient refunds. Owner may handle the whole flow in a single-owner clinic. Distinct requester and approver can be required where staffing permits. Prevent impossible configurations.

Request, approval, return in progress and posted reversal are distinct. Approval never changes net cash. Use one active request per collection, one exclusive return claim before manual handover and a unique full reversal linked to the original. Require method, amount, actor, timestamp and external reference where applicable. No funds move through this app. If a handover is uncertain, freeze further attempts pending owner reconciliation. Never tell staff to pay twice. A rejected request leaves the original paid. No deletion or rewriting of errors. Handle incorrect records without actual funds through F04 review, never a fictitious refund.

Default full return for cancelled clinic service. Patient cancellations, no-shows and completed care require owner review. The pilot applies optional evidence and separate approval to every reason in a branch. Per-reason exceptions are deferred. No automatic deductions. Paid cancellation, move or no-show stays blocked until full reversal. Revalidate visit state before posting and again before the requested change. No automatic visit mutation. A continuing payable visit after reversal requires owner review under I04. Partial returns, forfeitures and recharging a reversed visit require a new integrity contract.

## P3 · Doctor compensation

Default tracking off. Do not assume a split. Configure doctor percentage in basis points, fixed doctor amount per visit, or fixed clinic retention with remainder to doctor. Validate 0–10000 basis points and fixed amounts no greater than the quoted fee. Zero-fee visits allocate zero. For percentages round the doctor share half up once to integer paise, clinic receives the exact remainder. Example on ₹500 with a 70% doctor share gives ₹350 to doctor and ₹150 to clinic.

Recognize once when both completed and paid, on the later event. Show collected but unearned amounts separately. Reverse exactly the stored shares on a later reversal, never recompute. Show negative adjustments separately after settlement. No payouts. Owner-only reporting. Branch and practitioner totals must reconcile to the ledger with unallocated and unearned amounts explicit.

## P4 · Verification and delivery

- M4-01 covers policy revisions, manual collection and owner-controlled full returns. Follow C02 and C06. Serialize on visit then financial rows in canonical order. Recheck eligibility under lock. Never hold a transaction during human approval or external verification. Commit business records, audit, receipt and outbox together.
- M4-02 covers local-day reports and compensation projections. Capture compensation terms in M4-01 even before reports ship.
- A14 and T17 remain mandatory. Race collection against collection, cancellation, move and no-show. Race approval, return claim and reversal from two desks. Exercise response loss before and after commit, same-key retry, midnight posting, duplicate external references and role revocation. Verify exactly one durable effect and bounded recovery.
- A17. Exercise all timing modes, disabled tracking, inherited settings and resets, concurrent edits, free visits, wrong branch and doctor denial. Verify later edits never rewrite booked fees, splits or receipts. Test both payment/completion orders, percentage rounding, fixed limits, full refund before and after recognition and day boundaries. Confirm pending requests never count as cash. Keyboard and phone review must show method, amount and next permitted action.
