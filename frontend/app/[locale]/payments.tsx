"use client";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  Banknote,
  ChevronLeft,
  ChevronRight,
  LockKeyhole,
  RefreshCw,
} from "lucide-react";
import { FinanceAdmin } from "./finance-admin";
import "./payments.css";

export type PaymentsProps = {
  base: string;
  csrf: string;
  owner: boolean;
  branch: string;
  refresh: () => void;
  lock: () => void;
  initialSession?: string;
  initialDate?: string;
  back?: () => void;
};

type View = "desk" | "settings" | "report";
type PaymentState =
  | "UNTRACKED"
  | "FREE"
  | "DUE"
  | "VOID"
  | "PAID"
  | "REQUESTED"
  | "APPROVED"
  | "RETURNING"
  | "REVIEW"
  | "REVERSED";
type PaymentTiming = "BEFORE_CONSULTATION" | "AFTER_CONSULTATION" | "FLEXIBLE";
type PaymentAction =
  | "COLLECT"
  | "REQUEST"
  | "APPROVE"
  | "REJECT"
  | "CLAIM"
  | "REVERSE"
  | "UNCERTAIN"
  | "RESUME";
type Phase = "idle" | "saving" | "unknown" | "escalate";

type Visit = {
  appointmentId: string;
  appointmentVersion: number;
  displayName: string;
  localRef: string;
  practitioner: string;
  status: string;
  feePaise: number;
  state: PaymentState;
  version: number;
  timing: PaymentTiming;
  methods: string[];
  canRequest: boolean;
  canApprove: boolean;
  allowAlternate: boolean;
  method: string | null;
  receipt: string | null;
  collectedAt?: string | null;
  serviceDay?: string;
  reason: string | null;
  claimId: string | null;
  refundReceipt: string | null;
};

type CommandBody = {
  action: PaymentAction;
  expectedVersion: number;
  appointmentVersion: number;
  amountPaise: number;
  method?: string;
  verified?: true;
  reference?: string;
  reason?: string;
  claimId?: string;
};

type CommandResponse = { id: string; version: number; action: string };
type Intent = {
  appointmentId: string;
  body: CommandBody;
  key: string;
  summary: string;
};
type Draft = { visit: Visit; action: PaymentAction };

class ApiError extends Error {
  constructor(
    readonly code: string,
    readonly status: number,
  ) {
    super(code);
  }
}

const REF_RE = /^[A-Za-z0-9-]{6,64}$/;
const ALL_METHODS = ["CASH", "UPI"] as const;

const dayOf = (d: Date) =>
  new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Kolkata" }).format(d);

function shiftDay(iso: string, delta: number) {
  const d = new Date(iso + "T00:00:00Z");
  d.setUTCDate(d.getUTCDate() + delta);
  return dayOf(d);
}

type ReceiptData = {
  branch: string; patient: string; patientId: string; doctor: string; day: string;
  receipt: string; amount: number; method: string | null; collectedAt?: string | null;
  refundReceipt?: string | null;
};

export function Receipt({data, disabled}: {data: ReceiptData; disabled: boolean}) {
  const [failed, setFailed] = useState(false);
  const short = data.receipt.slice(0,8).toUpperCase();
  const lines = [
    data.branch, "Payment receipt · " + short,
    data.patient + " · " + data.patientId, data.doctor,
    "Visit date: " + data.day,
    "Collected: " + formatInr(data.amount) + " · " + (data.method ?? "Method unavailable"),
    ...(data.collectedAt ? ["Recorded: " + new Date(data.collectedAt).toLocaleString(
      "en-IN", {dateStyle:"medium",timeStyle:"short",timeZone:"Asia/Kolkata"}) + " IST"] : []),
    ...(data.refundReceipt ? ["Refunded · " + data.refundReceipt] : []),
  ];
  function print() {
    if (disabled) return;
    const frame = document.createElement("iframe");
    frame.title = "Payment receipt";
    frame.style.cssText = "position:fixed;width:0;height:0;border:0;bottom:0";
    document.body.appendChild(frame);
    try {
      const doc = frame.contentDocument;
      if (!doc || !frame.contentWindow) throw Error("Print unavailable");
      doc.title = "Payment receipt";
      for (const line of [...lines, "Receipt: " + data.receipt]) {
        const el = doc.createElement(doc.body.childElementCount < 2 ? "h2" : "p");
        el.textContent = line;
        doc.body.appendChild(el);
      }
      frame.contentWindow.print();
      setFailed(false);
    } catch {
      setFailed(true);
    } finally {
      frame.remove();
    }
  }
  return <div className="desk-receipt">
    <details>
      <summary>Receipt · {short}</summary>
      {lines.slice(2).map((line,index) => <small key={index}>{line}</small>)}
      <small className="payments-ref">Receipt: {data.receipt}</small>
    </details>
    <button className="soft" type="button" disabled={disabled} onClick={print}>Print receipt</button>
    {failed && <span role="alert">Check your browser’s print settings and try again.</span>}
  </div>;
}

function formatInr(paise: number) {
  const sign = paise < 0 ? "-" : "";
  const abs = Math.abs(paise);
  const whole = Math.floor(abs / 100).toLocaleString("en-IN");
  const rem = abs % 100;
  return sign + "₹" + whole + (rem ? "." + String(rem).padStart(2, "0") : "");
}

const visitStatusLabels: Record<string, string> = {
  CONFIRMED: "Confirmed",
  CHECKED_IN: "Checked in",
  IN_CONSULTATION: "In consultation",
  COMPLETED: "Completed",
  NO_SHOW: "No-show",
  CANCELLED: "Cancelled",
  RESCHEDULED: "Rescheduled",
};

const stateLabels: Record<PaymentState, string> = {
  UNTRACKED: "Untracked",
  FREE: "Free",
  DUE: "Due",
  VOID: "Void",
  PAID: "Paid",
  REQUESTED: "Refund requested",
  APPROVED: "Refund approved",
  RETURNING: "Refund in progress",
  REVIEW: "Owner review",
  REVERSED: "Refunded",
};

const timingLabels: Record<PaymentTiming, string> = {
  BEFORE_CONSULTATION: "Collect before consultation",
  AFTER_CONSULTATION: "Collect after consultation",
  FLEXIBLE: "Collect before or after",
};

const confirmPayment: Record<PaymentAction, string> = {
  COLLECT: "Save payment",
  REQUEST: "Send refund request",
  APPROVE: "Approve this refund",
  REJECT: "Reject this request",
  CLAIM: "I’ll handle this refund",
  REVERSE: "Save refund record",
  UNCERTAIN: "Pause this refund",
  RESUME: "Continue to refund record",
};
const actionLabels: Record<PaymentAction, string> = {
  COLLECT: "Record payment",
  REQUEST: "Request refund",
  APPROVE: "Approve refund",
  REJECT: "Reject refund",
  CLAIM: "Handle this refund",
  REVERSE: "Record refund",
  UNCERTAIN: "Pause for review",
  RESUME: "Verify previous refund",
};

const errorMessages: Record<string, string> = {
  STEP_UP_REQUIRED:
    "Recent sign-in required. Sign in again to confirm this action.",
  MFA_STRENGTH_INSUFFICIENT: "Sign in with a passkey to confirm this action.",
  VERSION_CONFLICT:
    "Payment state changed. Review the refreshed visit before trying again.",
  APPOINTMENT_CHANGED:
    "Someone changed this visit. Check its current status before continuing.",
  INVALID_TRANSITION: "That payment action is no longer valid for this visit.",
  METHOD_DISABLED: "That payment method is currently disabled for this branch.",
  REFERENCE_ALREADY_USED:
    "This UPI reference was already recorded. Verify before retrying.",
  CLAIM_CONFLICT: "Another owner holds the active return claim for this visit.",
  DUAL_CONTROL_REQUIRED: "A different owner must approve this refund request.",
  EVIDENCE_REQUIRED:
    "Include a supporting reference such as REF-1234 in the reason.",
  VALIDATION_ERROR: "Check the entered details and try again.",
  NOT_FOUND: "This visit is no longer available in this branch.",
};

function promptNow(v: Visit) {
  if (v.state !== "DUE") return false;
  if (v.timing === "BEFORE_CONSULTATION") {
    return v.status === "CONFIRMED" || v.status === "CHECKED_IN";
  }
  if (v.timing === "AFTER_CONSULTATION") {
    return v.status === "COMPLETED";
  }
  return v.status === "CHECKED_IN" || v.status === "COMPLETED";
}

function validReason(raw: string) {
  const len = raw.trim().length;
  return len >= 3 && len <= 160;
}

export function Payments({
  base,
  csrf,
  owner,
  branch,
  refresh,
  lock,
  initialSession, initialDate, back,
}: PaymentsProps) {
  const [view, setView] = useState<View>("desk");
  const activeView: View = owner ? view : "desk";

  const [day, setDay] = useState(() => initialDate ?? dayOf(new Date()));
  const [sessionId, setSessionId] = useState(() => initialSession ?? "");
  const [online, setOnline] = useState(() =>
    typeof navigator === "undefined" ? true : navigator.onLine,
  );
  const [visits, setVisits] = useState<Visit[]>();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [stepUp, setStepUp] = useState(false);
  const [announcement, setAnnouncement] = useState("");
  const [phase, setPhase] = useState<Phase>("idle");
  const [pendingSummary, setPendingSummary] = useState("");

  const [draft, setDraft] = useState<Draft | null>(null);
  const [method, setMethod] = useState("CASH");
  const [reference, setReference] = useState("");
  const [reason, setReason] = useState("");
  const [verified, setVerified] = useState(false);

  const lifetime = useRef<AbortController | null>(null);
  const loadAbort = useRef<AbortController | null>(null);
  const loadSeq = useRef(0);
  const submitting = useRef(false);
  const intent = useRef<Intent | null>(null);
  const noticeRef = useRef<HTMLDivElement>(null);
  const formRef = useRef<HTMLFormElement>(null);
  const triggerRef = useRef<HTMLElement | null>(null);
  const rowRefs = useRef<Map<string, HTMLLIElement>>(new Map());
  const pendingFocus = useRef<
    | { kind: "notice" }
    | { kind: "form" }
    | { kind: "trigger"; el: HTMLElement | null }
    | { kind: "row"; id: string }
    | null
  >(null);

  const pending = phase !== "idle";
  const isActive = () =>
    lifetime.current !== null && !lifetime.current.signal.aborted;

  useEffect(() => {
    const onNet = () => setOnline(navigator.onLine);
    window.addEventListener("online", onNet);
    window.addEventListener("offline", onNet);
    return () => {
      window.removeEventListener("online", onNet);
      window.removeEventListener("offline", onNet);
    };
  }, []);

  useLayoutEffect(() => {
    const req = pendingFocus.current;
    if (!req) return;
    if (req.kind === "notice") {
      pendingFocus.current = null;
      noticeRef.current?.focus();
    } else if (req.kind === "form") {
      pendingFocus.current = null;
      formRef.current?.focus();
    } else if (req.kind === "trigger") {
      pendingFocus.current = null;
      if (req.el && req.el.isConnected && !req.el.matches(":disabled")) {
        req.el.focus();
      }
    } else if (req.kind === "row" && !loading && !pending && visits) {
      pendingFocus.current = null;
      const row = rowRefs.current.get(req.id);
      const btn = row?.querySelector<HTMLButtonElement>(
        "button:not(:disabled)",
      );
      (btn ?? row)?.focus();
    }
  });

  function clearSensitive() {
    loadSeq.current += 1;
    loadAbort.current?.abort();
    loadAbort.current = null;
    intent.current = null;
    triggerRef.current = null;
    setVisits(undefined);
    setDraft(null);
    setMethod("CASH");
    setReference("");
    setReason("");
    setVerified(false);
    setPhase("idle");
    setPendingSummary("");
    setError("");
    setStepUp(false);
    setAnnouncement("");
  }

  function handleLock() {
    clearSensitive();
    lifetime.current?.abort();
    lock();
  }

  async function api<T>(
    path: string,
    body?: CommandBody,
    key?: string,
    signal = lifetime.current!.signal,
  ): Promise<T> {
    const headers: Record<string, string> = {};
    if (body) {
      headers["Content-Type"] = "application/json";
      headers["X-CSRF-Token"] = csrf;
    }
    if (key) headers["Idempotency-Key"] = key;
    const response = await fetch("/api/v1/" + base + path, {
      method: body ? "POST" : "GET",
      headers,
      body: body ? JSON.stringify(body) : undefined,
      cache: "no-store",
      signal: AbortSignal.any([signal, AbortSignal.timeout(10000)]),
    });
    if (signal.aborted) throw Error("aborted");
    let data: unknown = null;
    try {
      data = await response.json();
    } catch {
      if (
        response.status === 401 ||
        (!body && [403, 404].includes(response.status))
      ) {
        clearSensitive();
        lifetime.current?.abort();
        refresh();
        throw Error("access");
      }
      throw new ApiError("INVALID_RESPONSE", response.status);
    }
    if (signal.aborted) throw Error("aborted");
    const code =
      typeof data === "object" &&
      data !== null &&
      "error" in data &&
      typeof (data as { error?: { code?: unknown } }).error?.code === "string"
        ? (data as { error: { code: string } }).error.code
        : "UNKNOWN";
    if (
      response.status === 401 ||
      code === "CSRF_INVALID" ||
      code === "SESSION_REVOKED"
    ) {
      clearSensitive();
      lifetime.current?.abort();
      refresh();
      throw Error("access");
    }
    if (
      response.status === 403 &&
      code !== "STEP_UP_REQUIRED" &&
      code !== "MFA_STRENGTH_INSUFFICIENT"
    ) {
      clearSensitive();
      lifetime.current?.abort();
      refresh();
      throw Error("access");
    }
    if (!body && response.status === 404) {
      clearSensitive();
      lifetime.current?.abort();
      refresh();
      throw Error("access");
    }
    if (!response.ok) {
      throw new ApiError(code, response.status);
    }
    return data as T;
  }

  async function load(announceText?: string): Promise<Visit[] | null> {
    if (!isActive()) return null;
    loadAbort.current?.abort();
    const ctrl = new AbortController();
    loadAbort.current = ctrl;
    const seq = ++loadSeq.current;
    const combined = AbortSignal.any([lifetime.current!.signal, ctrl.signal]);
    setLoading(true);
    try {
      const query = sessionId
        ? "payments?sessionId=" + encodeURIComponent(sessionId)
        : "payments?day=" + encodeURIComponent(day);
      const data = await api<{ items: Visit[] }>(
        query,
        undefined,
        undefined,
        combined,
      );
      if (seq !== loadSeq.current || !isActive()) return null;
      if (!data || !Array.isArray(data.items))
        throw new ApiError("INVALID_RESPONSE", 500);
      setVisits(data.items);
      setError((prev) => (prev.startsWith("Could not load") ? "" : prev));
      if (announceText) setAnnouncement(announceText);
      return data.items;
    } catch (e) {
      if (seq !== loadSeq.current || !isActive()) return null;
      if (
        e instanceof Error &&
        (e.message === "aborted" || e.message === "access")
      ) {
        return null;
      }
      setVisits(undefined);
      setError("Could not load payments. Check your connection and retry.");
      return null;
    } finally {
      if (seq === loadSeq.current && isActive()) setLoading(false);
    }
  }

  useEffect(() => {
    const ctrl = new AbortController();
    lifetime.current = ctrl;
    queueMicrotask(() => {
      if (ctrl.signal.aborted) return;
      clearSensitive();
      if (activeView === "desk") void load();
    });
    return () => {
      loadSeq.current += 1;
      loadAbort.current?.abort();
      ctrl.abort();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [base, day, sessionId, activeView]);

  function openAction(visit: Visit, action: PaymentAction) {
    if (pending || !online) return;
    triggerRef.current =
      document.activeElement instanceof HTMLElement
        ? document.activeElement
        : null;
    setError("");
    setStepUp(false);
    setDraft({ visit, action });
    setReference("");
    setReason("");
    setVerified(false);
    if (action === "COLLECT") {
      setMethod(visit.methods[0] ?? "CASH");
    } else if (action === "REVERSE") {
      setMethod(visit.method ?? "CASH");
    } else {
      setMethod("CASH");
    }
    pendingFocus.current = { kind: "form" };
  }

  function cancelDraft() {
    const el = triggerRef.current;
    triggerRef.current = null;
    setDraft(null);
    setReference("");
    setReason("");
    setVerified(false);
    pendingFocus.current = { kind: "trigger", el };
  }

  function buildBody(current: Draft): CommandBody | null {
    const { visit, action } = current;
    const baseBody: CommandBody = {
      action,
      expectedVersion: visit.version,
      appointmentVersion: visit.appointmentVersion,
      amountPaise: visit.feePaise,
    };
    if (action === "COLLECT") {
      if (!verified || !visit.methods.includes(method)) return null;
      if (method === "UPI") {
        const ref = reference.trim();
        if (!REF_RE.test(ref)) return null;
        return { ...baseBody, method, verified: true, reference: ref };
      }
      return { ...baseBody, method, verified: true };
    }
    if (
      action === "REQUEST" ||
      action === "APPROVE" ||
      action === "REJECT" ||
      action === "UNCERTAIN"
    ) {
      if (!validReason(reason)) return null;
      return { ...baseBody, reason: reason.trim() };
    }
    if (action === "CLAIM") {
      return baseBody;
    }
    if (action === "REVERSE") {
      if (!visit.claimId || !verified) return null;
      const chosen = visit.allowAlternate ? method : (visit.method ?? "CASH");
      const alternate = visit.method !== null && chosen !== visit.method;
      if (alternate && !validReason(reason)) return null;
      if (chosen === "UPI") {
        const ref = reference.trim();
        if (!REF_RE.test(ref)) return null;
        return {
          ...baseBody,
          claimId: visit.claimId,
          verified: true,
          method: chosen,
          reference: ref,
          ...(alternate ? { reason: reason.trim() } : {}),
        };
      }
      return {
        ...baseBody,
        claimId: visit.claimId,
        verified: true,
        method: chosen,
        ...(alternate ? { reason: reason.trim() } : {}),
      };
    }
    if (action === "RESUME") {
      if (!verified || !validReason(reason)) return null;
      return { ...baseBody, reason: reason.trim(), verified: true };
    }
    return null;
  }

  async function execute(job: Intent) {
    setPendingSummary(job.summary);
    setPhase("saving");
    setError("");
    setStepUp(false);
    try {
      const res = await api<CommandResponse>(
        "payments/" + encodeURIComponent(job.appointmentId),
        job.body,
        job.key,
      );
      if (
        res.action !== job.body.action ||
        typeof res.id !== "string" ||
        res.version !== job.body.expectedVersion + 1
      ) {
        setPhase("unknown");
        pendingFocus.current = { kind: "notice" };
        return;
      }
      intent.current = null;
      triggerRef.current = null;
      setDraft(null);
      setPhase("idle");
      setPendingSummary("");
      const receiptNote =
        res.action === "COLLECT" || res.action === "REVERSE"
          ? " Receipt " + res.id.slice(0,8).toUpperCase() + "."
          : "";
      pendingFocus.current = { kind: "row", id: job.appointmentId };
      await load(job.summary + " confirmed." + receiptNote);
    } catch (e) {
      if (!isActive()) return;
      if (
        e instanceof Error &&
        (e.message === "aborted" || e.message === "access")
      )
        return;
      if (e instanceof ApiError) {
        if (e.code === "IN_PROGRESS" || e.code === "RESOURCE_BUSY") {
          setPhase("unknown");
          pendingFocus.current = { kind: "notice" };
          return;
        }
        if (e.code === "KEY_REUSED" || e.code === "KEY_EXPIRED") {
          setPhase("escalate");
          pendingFocus.current = { kind: "notice" };
          return;
        }
        if (
          e.status === 403 &&
          (e.code === "STEP_UP_REQUIRED" ||
            e.code === "MFA_STRENGTH_INSUFFICIENT")
        ) {
          intent.current = null;
          setPhase("idle");
          setPendingSummary("");
          setStepUp(true);
          setError(errorMessages[e.code]);
          pendingFocus.current = { kind: "notice" };
          return;
        }
        if ([400, 404, 409, 422].includes(e.status)) {
          intent.current = null;
          triggerRef.current = null;
          setDraft(null);
          setPhase("idle");
          setPendingSummary("");
          setError(
            errorMessages[e.code] ??
              "Payment update was rejected. Review the refreshed list before trying again.",
          );
          pendingFocus.current = { kind: "notice" };
          await load();
          return;
        }
      }
      setPhase("unknown");
      pendingFocus.current = { kind: "notice" };
    }
  }

  async function submitDraft() {
    if (!draft || !online || pending || submitting.current) return;
    const body = buildBody(draft);
    if (!body) return;
    submitting.current = true;
    try {
      const job: Intent = {
        appointmentId: draft.visit.appointmentId,
        body,
        key: crypto.randomUUID(),
        summary:
          actionLabels[draft.action] +
          " (" +
          formatInr(draft.visit.feePaise) +
          ") for " +
          draft.visit.displayName,
      };
      intent.current = job;
      await execute(job);
    } finally {
      submitting.current = false;
    }
  }

  async function retrySameKey() {
    if (!online || submitting.current || phase !== "unknown" || !intent.current)
      return;
    submitting.current = true;
    try {
      await execute(intent.current);
    } finally {
      submitting.current = false;
    }
  }

  async function checkStatus() {
    if (!online || submitting.current || phase !== "unknown" || !intent.current)
      return;
    submitting.current = true;
    try {
      const job = intent.current;
      const latest = await load();
      if (!latest || !isActive()) return;
      const match = latest.find((v) => v.appointmentId === job.appointmentId);
      if (match && match.version > job.body.expectedVersion) {
        intent.current = null;
        triggerRef.current = null;
        setDraft(null);
        setPhase("idle");
        setPendingSummary("");
        setAnnouncement(
          "Visit updated to " +
            stateLabels[match.state] +
            ". Review before taking any further action.",
        );
        pendingFocus.current = { kind: "row", id: match.appointmentId };
      } else {
        setAnnouncement(
          "No recorded change found yet. You may retry the exact same request.",
        );
        pendingFocus.current = { kind: "notice" };
      }
    } finally {
      submitting.current = false;
    }
  }

  const items = visits ?? [];
  const cash = items.reduce((total, v) =>
    total + (v.method === "CASH" && v.receipt ? v.feePaise : 0), 0);
  const dueCount = items.filter((v) => v.state === "DUE").length;
  const paidCount = items.filter((v) => v.state === "PAID").length;
  const pendingRefundCount = items.filter((v) =>
    ["REQUESTED", "APPROVED", "RETURNING", "REVIEW"].includes(v.state),
  ).length;
  const reversedCount = items.filter((v) => v.state === "REVERSED").length;
  const canSubmit =
    draft !== null && online && !pending && buildBody(draft) !== null;

  return (
    <div className="payments">
      {owner && (
        <div
          className="payments-tabs"
          role="tablist"
          aria-label="Payments sections"
        >
          {(
            [
              ["desk", "Desk"],
              ["settings", "Settings"],
              ["report", "Report"],
            ] as const
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              role="tab"
              aria-selected={activeView === id}
              className={activeView === id ? "solid" : "soft"}
              disabled={pending}
              onClick={() => {
                setDraft(null);
                setError("");
                setStepUp(false);
                setView(id);
              }}
            >
              {label}
            </button>
          ))}
        </div>
      )}

      {activeView !== "desk" ? (
        <FinanceAdmin
          view={activeView}
          base={base}
          csrf={csrf}
          refresh={refresh}
          branch={branch}
        />
      ) : (
        <>
          <div className="bar payments-bar">
            {back && <button className="soft" disabled={pending || !!draft} onClick={back}>Back to queue</button>}
            <div className="picker">
              <button
                type="button"
                aria-label="Previous service date"
                disabled={pending}
                onClick={() => {
                  setSessionId("");
                  setDay(shiftDay(day, -1));
                }}
              >
                <ChevronLeft size={18} />
              </button>
              <input
                type="date"
                aria-label="Service date"
                value={day}
                disabled={pending}
                onChange={(e) => {
                  if (e.target.value) {
                    setSessionId("");
                    setDay(e.target.value);
                  }
                }}
              />
              <button
                type="button"
                aria-label="Next service date"
                disabled={pending}
                onClick={() => {
                  setSessionId("");
                  setDay(shiftDay(day, 1));
                }}
              >
                <ChevronRight size={18} />
              </button>
            </div>
            <button
              type="button"
              className="soft"
              disabled={pending}
              onClick={() => {
                setSessionId("");
                setDay(dayOf(new Date()));
              }}
            >
              Today
            </button>
            {sessionId && (
              <button
                type="button"
                className="soft"
                disabled={pending}
                onClick={() => setSessionId("")}
              >
                Session filter active · Show full day
              </button>
            )}
            <button
              type="button"
              className="soft"
              aria-label="Refresh payments"
              disabled={!online || pending}
              onClick={() => void load("Payments refreshed.")}
            >
              <RefreshCw size={18} />
              Refresh
            </button>
          </div>

          <div className="payments-live" aria-live="polite" aria-atomic="true">
            {announcement}
          </div>

          {!online && (
            <div role="alert" className="notice bad">
              Offline. Reconnect before recording collections or refunds.
            </div>
          )}

          {pending && (
            <div
              className={phase === "saving" ? "notice" : "notice bad"}
              role={phase === "saving" ? "status" : "alert"}
              tabIndex={-1}
              ref={noticeRef}
            >
              <p>
                {phase === "saving"
                  ? "Recording payment update…"
                  : phase === "escalate"
                    ? "We couldn’t confirm whether this was saved. Ask the owner to check the payment record before collecting or refunding any money."
                    : "Payment status is uncertain. Do not collect or hand over funds again. Check current status or retry the exact same request."}
              </p>
              {pendingSummary && <small>Pending: {pendingSummary}</small>}
              <div className="payments-actions">
                {phase === "unknown" && (
                  <>
                    <button
                      type="button"
                      className="soft"
                      disabled={!online}
                      onClick={() => void checkStatus()}
                    >
                      Check current status
                    </button>
                    <button
                      type="button"
                      className="solid"
                      disabled={!online}
                      onClick={() => void retrySameKey()}
                    >
                      Retry same request
                    </button>
                  </>
                )}
                {phase === "escalate" && (
                  <button
                    type="button"
                    className="solid"
                    disabled={!online}
                    onClick={() => {
                      intent.current = null;
                      setDraft(null);
                      setPhase("idle");
                      setPendingSummary("");
                      void load("Payments refreshed.");
                    }}
                  >
                    Refresh status
                  </button>
                )}
                <button type="button" className="soft" onClick={handleLock}>
                  <LockKeyhole size={16} />
                  Lock desk
                </button>
              </div>
            </div>
          )}

          {error && !pending && (
            <div
              className="notice bad"
              role="alert"
              tabIndex={-1}
              ref={noticeRef}
            >
              <p>{error}</p>
              {stepUp && (
                <div className="payments-actions">
                  <button type="button" className="solid" onClick={refresh}>
                    Check session
                  </button>
                </div>
              )}
            </div>
          )}

          {visits && !loading && (
            <div className="payment-scope">
              <strong>{sessionId ? "This session" : "All visits on this date"}</strong>
              <span>Cash collected for these visits · {formatInr(cash)} before refunds</span>
            </div>
          )}
          <dl className="payments-counts" aria-label="Payment summary">
            <div>
              <dt>Due</dt>
              <dd>{visits ? dueCount : "…"}</dd>
            </div>
            <div>
              <dt>Paid</dt>
              <dd>{visits ? paidCount : "…"}</dd>
            </div>
            <div>
              <dt>Pending refund</dt>
              <dd>{visits ? pendingRefundCount : "…"}</dd>
            </div>
            <div>
              <dt>Refunded</dt>
              <dd>{visits ? reversedCount : "…"}</dd>
            </div>
          </dl>

          {draft && !pending && (
            <form
              className="panel payments-form"
              ref={formRef}
              tabIndex={-1}
              autoComplete="off"
              onKeyDown={(e) => {
                if (e.key === "Escape") {
                  e.preventDefault();
                  cancelDraft();
                }
              }}
              onSubmit={(e) => {
                e.preventDefault();
                void submitDraft();
              }}
            >
              <h3>
                {actionLabels[draft.action]} · {draft.visit.displayName} (
                {draft.visit.localRef})
              </h3>
              <p className="payments-meta">
                {draft.visit.practitioner} · Exact amount:{" "}
                <strong>{formatInr(draft.visit.feePaise)}</strong> · Visit:{" "}
                {visitStatusLabels[draft.visit.status] ?? draft.visit.status}
              </p>

              {draft.action === "COLLECT" && (
                <p className="payments-note">
                  Take payment in cash or check that the UPI payment reached the
                  clinic. This app only saves the record.
                </p>
              )}
              {draft.action === "REVERSE" && (
                <p className="payments-note">
                  Save this only after the patient receives the money. If you’re
                  unsure, go back and choose Pause for review.
                </p>
              )}
              {draft.action === "REQUEST" && (
                <p className="payments-note">
                  This asks an owner to review the refund. No money will be
                  sent.
                </p>
              )}
              {draft.action === "APPROVE" && (
                <p className="payments-note">
                  Approving this refund does not send money. An owner must still
                  return the money and record it here.
                </p>
              )}
              {draft.action === "REJECT" && (
                <p className="payments-note">
                  The payment will stay marked as paid. No refund will be
                  recorded.
                </p>
              )}
              {draft.action === "CLAIM" && (
                <p className="payments-note">
                  Only you can record this refund once you take it on. Check
                  that nobody has already paid the patient.
                </p>
              )}
              {draft.action === "UNCERTAIN" && (
                <p className="payments-note">
                  An owner must check whether the patient received the money. Do
                  not pay again.
                </p>
              )}
              {draft.action === "RESUME" && (
                <p className="payments-note">
                  Continue only if the patient already received the money.
                  You’ll need to save the refund on the next screen. Do not pay
                  again.
                </p>
              )}

              {(draft.action === "COLLECT" || draft.action === "REVERSE") && (
                <label className="payments-field">
                  Method
                  {draft.action === "REVERSE" && !draft.visit.allowAlternate ? (
                    <input
                      type="text"
                      readOnly
                      value={draft.visit.method ?? "CASH"}
                    />
                  ) : (
                    <select
                      value={method}
                      onChange={(e) => {
                        setMethod(e.target.value);
                        if (e.target.value !== "UPI") setReference("");
                      }}
                    >
                      {(draft.action === "COLLECT"
                        ? draft.visit.methods
                        : ALL_METHODS
                      ).map((m) => (
                        <option key={m} value={m}>
                          {m}
                        </option>
                      ))}
                    </select>
                  )}
                </label>
              )}

              {(draft.action === "COLLECT" || draft.action === "REVERSE") &&
                (draft.action === "REVERSE" && !draft.visit.allowAlternate
                  ? draft.visit.method === "UPI"
                  : method === "UPI") && (
                  <label className="payments-field">
                    UPI reference (6–64 letters, digits or hyphen)
                    <input
                      type="text"
                      value={reference}
                      minLength={6}
                      maxLength={64}
                      required
                      placeholder="e.g. UTR-402918273"
                      onChange={(e) => setReference(e.target.value)}
                    />
                  </label>
                )}

              {(draft.action === "REQUEST" ||
                draft.action === "APPROVE" ||
                draft.action === "REJECT" ||
                draft.action === "UNCERTAIN" ||
                draft.action === "RESUME" ||
                (draft.action === "REVERSE" &&
                  draft.visit.allowAlternate &&
                  draft.visit.method !== null &&
                  method !== draft.visit.method)) && (
                <label className="payments-field">
                  {draft.action === "REVERSE"
                    ? "Alternate return method reason (3–160 chars)"
                    : "Reason / supporting reference (3–160 chars, no sensitive details)"}
                  <input
                    type="text"
                    value={reason}
                    minLength={3}
                    maxLength={160}
                    required
                    onChange={(e) => setReason(e.target.value)}
                  />
                </label>
              )}

              {(draft.action === "COLLECT" ||
                draft.action === "REVERSE" ||
                draft.action === "RESUME") && (
                <label className="payments-check">
                  <input
                    type="checkbox"
                    checked={verified}
                    onChange={(e) => setVerified(e.target.checked)}
                  />
                  <span>
                    {draft.action === "COLLECT"
                      ? `I checked that the clinic received ${formatInr(draft.visit.feePaise)} by ${method === "CASH" ? "cash" : "UPI"}.`
                      : draft.action === "REVERSE"
                        ? `I verified ${formatInr(draft.visit.feePaise)} was already returned to the patient.`
                        : "I checked that the patient already received this refund."}
                  </span>
                </label>
              )}

              <div className="payments-actions">
                <button type="submit" className="solid" disabled={!canSubmit}>
                  {confirmPayment[draft.action]}
                </button>
                <button type="button" className="soft" onClick={cancelDraft}>
                  Cancel
                </button>
              </div>
            </form>
          )}

          {loading && !visits ? (
            <div className="panel payments-empty" role="status">
              Loading payments…
            </div>
          ) : !items.length ? (
            <div className="panel empty">
              <Banknote size={28} />
              <p>
                No visits found for this{" "}
                {sessionId ? "session" : "service date"}.
              </p>
            </div>
          ) : (
            <ul className="payments-list">
              {items.map((v) => {
                const highlight = promptNow(v);
                return (
                  <li
                    key={v.appointmentId}
                    className="payments-item"
                    data-state={v.state}
                    data-prompt={highlight}
                    tabIndex={-1}
                    ref={(el) => {
                      if (el) rowRefs.current.set(v.appointmentId, el);
                      else rowRefs.current.delete(v.appointmentId);
                    }}
                  >
                    <div className="payments-item-head">
                      <div className="payments-patient">
                        <strong>{v.displayName}</strong>
                        <small>
                          {v.localRef} · {v.practitioner}
                        </small>
                      </div>
                      <div className="payments-amount">
                        <strong>{formatInr(v.feePaise)}</strong>
                        {v.method && <small>{v.method}</small>}
                      </div>
                      <div className="payments-badges">
                        <span className="tag">
                          {visitStatusLabels[v.status] ?? v.status}
                        </span>
                        <span
                          className="tag payments-state"
                          data-state={v.state}
                        >
                          {stateLabels[v.state]}
                        </span>
                      </div>
                    </div>

                    <div className="payments-details">
                      {v.state === "DUE" && (
                        <small
                          className={highlight ? "payments-prompt" : undefined}
                        >
                          {timingLabels[v.timing]}
                          {highlight ? " · Action needed" : ""}
                        </small>
                      )}
                      {v.state === "FREE" && (
                        <small>Zero fee · No payment required.</small>
                      )}
                      {v.state === "UNTRACKED" && (
                        <small>Payment tracking off for this visit.</small>
                      )}
                      {v.state === "VOID" && <small>No payment due.</small>}
                      {v.receipt && <Receipt disabled={loading || pending || !!draft} data={{
                        branch, patient:v.displayName, patientId:v.localRef, doctor:v.practitioner,
                        day:v.serviceDay ?? day, receipt:v.receipt, amount:v.feePaise,
                        method:v.method, collectedAt:v.collectedAt, refundReceipt:v.refundReceipt,
                      }}/>}
                      {v.refundReceipt && (
                        <small className="payments-ref">
                          Refund receipt: {v.refundReceipt}
                        </small>
                      )}
                      {v.reason && <small>Note: {v.reason}</small>}
                      {v.state === "APPROVED" && (
                        <small>
                          Approved only. The app hasn’t sent any money. Check
                          with the owner before paying the patient.
                        </small>
                      )}
                      {v.state === "RETURNING" && !v.claimId && (
                        <small className="payments-warn">
                          Another owner is handling this refund. Do not pay
                          again.
                        </small>
                      )}
                      {v.state === "REVIEW" && (
                        <small className="payments-warn">
                          <AlertTriangle size={14} /> Refund paused. An owner needs to check
                          if the patient received the money. Do not pay twice.
                        </small>
                      )}
                    </div>

                    <div className="payments-actions">
                      {v.state === "PAID" && v.canRequest && (
                        <small>A refund request goes to the owner for approval. It does not send money.
                          Wait for approval before returning the full fee outside the app.</small>
                      )}
                      {v.state === "DUE" && v.methods.length > 0 && (
                        <button
                          type="button"
                          className="solid"
                          disabled={!online || pending}
                          onClick={() => openAction(v, "COLLECT")}
                        >
                          Collect {formatInr(v.feePaise)}
                        </button>
                      )}
                      {v.state === "DUE" && v.methods.length === 0 && (
                        <small className="payments-warn">
                          No active collection methods enabled.
                        </small>
                      )}
                      {v.state === "PAID" && v.canRequest && (
                        <button
                          type="button"
                          className="soft"
                          disabled={!online || pending}
                          onClick={() => openAction(v, "REQUEST")}
                        >
                          Request refund
                        </button>
                      )}
                      {v.state === "REQUESTED" && owner && v.canApprove && (
                        <>
                          <button
                            type="button"
                            className="solid"
                            disabled={!online || pending}
                            onClick={() => openAction(v, "APPROVE")}
                          >
                            Approve refund
                          </button>
                          <button
                            type="button"
                            className="soft"
                            disabled={!online || pending}
                            onClick={() => openAction(v, "REJECT")}
                          >
                            Reject refund
                          </button>
                        </>
                      )}
                      {v.state === "APPROVED" && owner && (
                        <button
                          type="button"
                          className="solid"
                          disabled={!online || pending}
                          onClick={() => openAction(v, "CLAIM")}
                        >
                          Handle this refund
                        </button>
                      )}
                      {v.state === "RETURNING" && owner && (
                        <>
                          {v.claimId && (
                            <button
                              type="button"
                              className="solid"
                              disabled={!online || pending}
                              onClick={() => openAction(v, "REVERSE")}
                            >
                              Record refund
                            </button>
                          )}
                          <button
                            type="button"
                            className="soft"
                            disabled={!online || pending}
                            onClick={() => openAction(v, "UNCERTAIN")}
                          >
                            Pause for review
                          </button>
                        </>
                      )}
                      {v.state === "REVIEW" && owner && (
                        <button
                          type="button"
                          className="solid"
                          disabled={!online || pending}
                          onClick={() => openAction(v, "RESUME")}
                        >
                          Verify previous refund
                        </button>
                      )}
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </>
      )}
    </div>
  );
}
