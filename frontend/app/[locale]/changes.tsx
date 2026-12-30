"use client";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Clock3,
  LockKeyhole,
  RefreshCw,
  X,
} from "lucide-react";
import type {
  AvailabilityResponse,
  DeskSession,
  QueueItem,
  QueueView,
} from "../../lib/api/generated/types";
import "./changes.css";

export type ChangeAction = "CANCEL" | "MOVE" | "PAUSED" | "OPEN" | "CLOSED";

type Props = {
  session: DeskSession;
  queue: QueueView;
  action: ChangeAction;
  item?: QueueItem;
  base: string;
  csrf: string;
  refresh: () => void;
  changed: () => void;
  lock: () => void;
  close: () => void;
};

type CancelReason =
  | "PATIENT_REQUEST"
  | "CLINIC_CLOSURE"
  | "DUPLICATE"
  | "OTHER"
  | "LEFT_BEFORE_CALL";

type DeskDayResponse = {
  sessions: DeskSession[];
};

type CancelResponse = {
  appointmentId: string;
  status: string;
  version: number;
};

type MoveResult = {
  previousAppointmentId: string;
  appointmentId: string;
  sessionId: string;
  status: string;
  version: number;
  feePaise: number;
  tokenNumber?: number | null;
  slotStart?: string | null;
};

type SessionStatusResponse = {
  sessionId: string;
  status: string;
  version: number;
};

type Intent = {
  key: string;
  method: "POST" | "PATCH";
  path: string;
  body: Record<string, unknown>;
  summary: string;
};

type Phase = "idle" | "saving" | "unknown" | "escalate" | "done";

const VALID_APPOINTMENT_STATUSES = [
  "CONFIRMED",
  "CANCELLED",
  "CHECKED_IN",
  "IN_CONSULTATION",
  "COMPLETED",
  "NO_SHOW",
  "RESCHEDULED",
];

const CONFIRMED_REASONS: Array<{ value: CancelReason; label: string }> = [
  { value: "PATIENT_REQUEST", label: "Patient request" },
  { value: "CLINIC_CLOSURE", label: "Clinic closure" },
  { value: "DUPLICATE", label: "Duplicate booking" },
  { value: "OTHER", label: "Other" },
];

const visitLabels: Record<string, string> = {
  CONFIRMED: "Confirmed",
  CHECKED_IN: "Checked in",
  IN_CONSULTATION: "In consultation",
  COMPLETED: "Completed",
  NO_SHOW: "No-show",
  CANCELLED: "Cancelled",
  RESCHEDULED: "Rescheduled",
};

const sessionLabels: Record<string, string> = {
  OPEN: "Open",
  PAUSED: "Paused",
  CLOSED: "Closed",
};

const conflicts: Record<string, string> = {
  STALE_VERSION:
    "This record changed. Review the updated details before trying again.",
  VERSION_CONFLICT:
    "This record changed. Review the updated details before trying again.",
  SLOT_OCCUPIED:
    "That time is already occupied. Choose another available time.",
  SLOT_TAKEN: "That time is already occupied. Choose another available time.",
  SLOT_PAST: "That time has passed. Choose a later time.",
  SPLIT_EXCEEDS_FEE:"The fixed split exceeds the consultation fee. Ask an owner to review payment settings.",
  FEE_CHANGED:
    "The consultation fee changed. Review the updated fee before confirming.",
  UNCHANGED_TARGET:
    "Choose a different session or time from the current appointment.",
  UNRESOLVED_VISITS:
    "This session cannot be closed while confirmed, checked-in, or active consultations remain.",
  LEAVE_OVERLAP:
    "This session cannot be reopened because the doctor has overlapping leave.",
  PRACTITIONER_UNAVAILABLE:
    "This doctor is no longer available for this session.",
  SESSION_PAUSED: "The new session is paused.",
  REVERSAL_REQUIRED:"Open Payments and ask the owner to verify a full refund before changing this visit.",
  SESSION_CLOSED: "This session is closed.",
  SESSION_FULL: "The new session has no remaining capacity.",
  SESSION_ENDED: "The new session has already ended.",
  DUPLICATE_VISIT: "This patient already has an appointment in that session.",
  INVALID_TRANSITION:
    "That change is no longer valid for this visit. Review the updated queue.",
  INVALID_SLOT: "That time is no longer available. Choose another time.",
  VALIDATION_ERROR: "Check the entered details and try again.",
};

class ApiError extends Error {
  constructor(
    readonly code: string,
    readonly status: number,
  ) {
    super(code);
  }
}

const time = (iso: string) =>
  new Date(iso).toLocaleTimeString("en-IN", {
    timeZone: "Asia/Kolkata",
    hour: "numeric",
    minute: "2-digit",
  });

const dateLabel = (iso: string) =>
  new Date(iso).toLocaleDateString("en-IN", {
    weekday: "short",
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "Asia/Kolkata",
  });

const istDay = (iso: string) =>
  new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Kolkata",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date(iso));

const money = (fee: number) =>
  new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    minimumFractionDigits: fee % 100 ? 2 : 0,
  }).format(fee / 100);

function placeText(item: QueueItem) {
  if (item.tokenNumber != null) return "Token " + item.tokenNumber;
  if (item.slotStart != null) return time(item.slotStart) + " IST";
  return "Unassigned place";
}

function actionHeading(action: ChangeAction) {
  switch (action) {
    case "CANCEL":
      return "Cancel visit";
    case "MOVE":
      return "Reschedule visit";
    case "PAUSED":
      return "Pause session";
    case "OPEN":
      return "Resume session";
    case "CLOSED":
      return "Close session";
  }
}

function confirmButtonLabel(action: ChangeAction) {
  switch (action) {
    case "CANCEL":
      return "Confirm cancellation";
    case "MOVE":
      return "Confirm reschedule";
    case "PAUSED":
      return "Confirm pause";
    case "OPEN":
      return "Confirm resume";
    case "CLOSED":
      return "Confirm closure";
  }
}

export default function Changes({
  session,
  queue,
  action,
  item,
  base,
  csrf,
  refresh,
  changed,
  lock,
  close,
}: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const closeBtn = useRef<HTMLButtonElement>(null);
  const notice = useRef<HTMLDivElement>(null);
  const lifetime = useRef<AbortController | null>(null);
  const dayAbort = useRef<AbortController | null>(null);
  const availAbort = useRef<AbortController | null>(null);
  const daySeq = useRef(0);
  const availSeq = useRef(0);
  const submitting = useRef(false);
  const intent = useRef<Intent | null>(null);

  const [phase, setPhase] = useState<Phase>("idle");
  const [online, setOnline] = useState(() => navigator.onLine);
  const [error, warn] = useState("");
  const [pendingSummary, setPendingSummary] = useState("");

  // Cancel state
  const isCheckedIn = item?.status === "CHECKED_IN";
  const [reason, setReason] = useState<CancelReason | "">(() =>
    item?.status === "CHECKED_IN" ? "LEFT_BEFORE_CALL" : "",
  );

  // Move state
  const [day, setDay] = useState(() => istDay(session.startsAt));
  const [daySessions, setDaySessions] = useState<DeskSession[]>([]);
  const [loadingDay, setLoadingDay] = useState(action === "MOVE");
  const [targetSessionId, setTargetSessionId] = useState("");
  const [availability, setAvailability] = useState<AvailabilityResponse>();
  const [loadingAvail, setLoadingAvail] = useState(false);
  const [selectedSlot, setSelectedSlot] = useState("");
  const [moveResult, setMoveResult] = useState<MoveResult>();
  const [moveHeaderStatus, setMoveHeaderStatus] = useState("");
  const [moveTargetMeta, setMoveTargetMeta] = useState<{
    practitioner: string;
    startsAt: string;
    endsAt: string;
  }>();

  const pending =
    phase === "saving" || phase === "unknown" || phase === "escalate";
  const isActive = () =>
    lifetime.current !== null && !lifetime.current.signal.aborted;

  const pendingFocus = useRef<{ current: HTMLElement | null } | null>(null);
  function focus(ref: { current: HTMLElement | null }) {
    pendingFocus.current = ref;
  }

  useLayoutEffect(() => {
    const target = pendingFocus.current?.current;
    if (target && !target.matches(":disabled")) {
      pendingFocus.current = null;
      target.focus();
    }
  });

  function clearSensitive() {
    daySeq.current += 1;
    availSeq.current += 1;
    dayAbort.current?.abort();
    dayAbort.current = null;
    availAbort.current?.abort();
    availAbort.current = null;
    intent.current = null;
    setDaySessions([]);
    setTargetSessionId("");
    setAvailability(undefined);
    setSelectedSlot("");
    setMoveResult(undefined);
    setMoveHeaderStatus("");
    setMoveTargetMeta(undefined);
    setReason("");
    setPendingSummary("");
    warn("");
  }

  function dismiss() {
    if (intent.current || submitting.current || pending) return;
    clearSensitive();
    dialog.current?.close();
    close();
  }

  function handleLock() {
    clearSensitive();
    lifetime.current?.abort();
    dialog.current?.close();
    lock();
  }

  async function api<T>(
    path: string,
    options?: {
      method?: "GET" | "POST" | "PATCH";
      body?: Record<string, unknown>;
      key?: string;
      signal?: AbortSignal;
      onSuccess?: (headers: Headers) => void;
    },
  ): Promise<T> {
    const signal = options?.signal ?? lifetime.current!.signal;
    const method = options?.method ?? (options?.body ? "POST" : "GET");
    const headers: Record<string, string> = {};
    if (options?.body) {
      headers["Content-Type"] = "application/json";
      headers["X-CSRF-Token"] = csrf;
    }
    if (options?.key) headers["Idempotency-Key"] = options.key;

    const response = await fetch("/api/v1/" + base + path, {
      method,
      headers,
      body: options?.body ? JSON.stringify(options.body) : undefined,
      cache: "no-store",
      signal: AbortSignal.any([signal, AbortSignal.timeout(8000)]),
    });
    if (signal.aborted) throw Error("closed");
    if ([401, 403, 404].includes(response.status)) {
      clearSensitive();
      lifetime.current?.abort();
      dialog.current?.close();
      close();
      refresh();
      throw Error("access");
    }
    let data: unknown;
    try {
      data = await response.json();
    } catch {
      throw new ApiError("INVALID_RESPONSE", response.status);
    }
    if (signal.aborted) throw Error("closed");
    if (!response.ok) {
      const code =
        typeof data === "object" &&
        data !== null &&
        "error" in data &&
        typeof (data as { error?: { code?: unknown } }).error?.code === "string"
          ? (data as { error: { code: string } }).error.code
          : "UNKNOWN";
      throw new ApiError(code, response.status);
    }
    options?.onSuccess?.(response.headers);
    return data as T;
  }

  async function loadDaySessions(nextDay: string) {
    if (!isActive()) return;
    availAbort.current?.abort();
    availSeq.current++;
    setLoadingAvail(false);
    dayAbort.current?.abort();
    const controller = new AbortController();
    dayAbort.current = controller;
    const seq = ++daySeq.current;
    const combined = AbortSignal.any([
      lifetime.current!.signal,
      controller.signal,
    ]);
    setLoadingDay(true);
    setDaySessions([]);
    setTargetSessionId("");
    setAvailability(undefined);
    setSelectedSlot("");
    warn("");
    if (!/^\d{4}-\d{2}-\d{2}$/.test(nextDay)) {
      setLoadingDay(false);
      return;
    }
    try {
      const data = await api<DeskDayResponse>(
        "desk?day=" + encodeURIComponent(nextDay),
        { signal: combined },
      );
      if (seq !== daySeq.current || !isActive()) return;
      const list = Array.isArray(data.sessions) ? data.sessions : [];
      const eligible = list.filter(
        (s) => s.sessionId !== session.sessionId || s.mode === "SLOT",
      );
      setDaySessions(eligible);
      const same = eligible.find(s => s.sessionId === session.sessionId && s.status === "OPEN");
      if (same) {
        setTargetSessionId(same.sessionId);
        void loadAvailability(same);
      }
    } catch {
      if (seq !== daySeq.current || !isActive()) return;
      warn("Could not load sessions for that day. Check your connection and retry.");
    } finally {
      if (seq === daySeq.current && isActive()) setLoadingDay(false);
    }
  }

  async function loadAvailability(
    target: DeskSession,
    preserveSlot?: string,
  ) {
    if (!isActive() || !item) return;
    availAbort.current?.abort();
    const controller = new AbortController();
    availAbort.current = controller;
    const seq = ++availSeq.current;
    const combined = AbortSignal.any([
      lifetime.current!.signal,
      controller.signal,
    ]);
    setLoadingAvail(true);
    setAvailability(undefined);
    if (!preserveSlot) setSelectedSlot("");
    try {
      const sameSessionSlot =
        target.sessionId === session.sessionId && target.mode === "SLOT";
      const query = sameSessionSlot
        ? "?replacementFor=" + encodeURIComponent(item.appointmentId)
        : "";
      const next = await api<AvailabilityResponse>(
        "sessions/" + target.sessionId + "/availability" + query,
        { signal: combined },
      );
      if (seq !== availSeq.current || !isActive()) return;
      if (
        next.sessionId !== target.sessionId ||
        typeof next.feePaise !== "number"
      ) {
        throw Error("shape");
      }
      setAvailability(next);
      const filteredSlots = filterSlots(next, target, item);
      if (preserveSlot && filteredSlots.includes(preserveSlot)) {
        setSelectedSlot(preserveSlot);
      } else {
        setSelectedSlot("");
      }
    } catch {
      if (seq !== availSeq.current || !isActive()) return;
      setAvailability(undefined);
      setSelectedSlot("");
      warn(
        "Could not load destination availability. Check your connection and retry.",
      );
    } finally {
      if (seq === availSeq.current && isActive()) setLoadingAvail(false);
    }
  }

  function filterSlots(
    avail: AvailabilityResponse,
    target: DeskSession,
    currentItem: QueueItem,
  ) {
    const raw = Array.isArray(avail.slotStarts) ? avail.slotStarts : [];
    const sameSession = target.sessionId === session.sessionId;
    if (!sameSession || !currentItem.slotStart) return raw;
    const currentMs = Date.parse(currentItem.slotStart);
    return raw.filter((slot) => Date.parse(slot) !== currentMs);
  }

  useEffect(() => {
    const controller = new AbortController();
    lifetime.current = controller;
    const el = dialog.current!;
    el.showModal();
    closeBtn.current?.focus();
    if (action === "MOVE") {
      queueMicrotask(() => {
        if (!controller.signal.aborted) void loadDaySessions(day);
      });
    }
    function network() {
      setOnline(navigator.onLine);
    }
    window.addEventListener("online", network);
    window.addEventListener("offline", network);
    return () => {
      daySeq.current += 1;
      availSeq.current += 1;
      dayAbort.current?.abort();
      availAbort.current?.abort();
      controller.abort();
      el.close();
      window.removeEventListener("online", network);
      window.removeEventListener("offline", network);
    };
    // Mounted for one explicit desk change action.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const targetSession = daySessions.find(
    (s) => s.sessionId === targetSessionId,
  );
  const sameSessionSlot =
    targetSession !== undefined &&
    targetSession.sessionId === session.sessionId &&
    targetSession.mode === "SLOT";
  const usableSlots =
    availability && targetSession && item
      ? filterSlots(availability, targetSession, item)
      : [];
  const fee = availability?.feePaise;

  const moveReady =
    action === "MOVE" &&
    item !== undefined &&
    targetSession !== undefined &&
    availability !== undefined &&
    availability.status === "OPEN" &&
    typeof fee === "number" &&
    (targetSession.mode === "SLOT"
      ? (sameSessionSlot || availability.remainingCapacity > 0) &&
        usableSlots.includes(selectedSlot)
      : availability.remainingCapacity > 0);

  const cancelReady =
    action === "CANCEL" &&
    item !== undefined &&
    (isCheckedIn
      ? reason === "LEFT_BEFORE_CALL"
      : CONFIRMED_REASONS.some((r) => r.value === reason));

  const sessionReady =
    action === "PAUSED" || action === "OPEN" || action === "CLOSED";

  const canConfirm =
    online &&
    !pending &&
    phase === "idle" &&
    (cancelReady || moveReady || sessionReady);

  function buildIntent(): Intent | null {
    const key = crypto.randomUUID();
    if (action === "CANCEL") {
      if (!item || !reason) return null;
      return {
        key,
        method: "POST",
        path: "appointments/" + item.appointmentId + "/transitions",
        body: {
          targetStatus: "CANCELLED",
          expectedVersion: item.version,
          reason,
        },
        summary:
          "Cancel visit for " + item.displayName + " (" + item.localRef + ")",
      };
    }
    if (action === "MOVE") {
      if (!item || !targetSession || fee == null) return null;
      const body: Record<string, unknown> = {
        expectedVersion: item.version,
        sessionId: targetSession.sessionId,
        expectedFeePaise: fee,
      };
      if (targetSession.mode === "SLOT") {
        body.slotStart = selectedSlot;
      }
      return {
        key,
        method: "POST",
        path: "appointments/" + item.appointmentId + "/reschedule",
        body,
        summary:
          "Reschedule " +
          item.displayName +
          " (" +
          item.localRef +
          ") to " +
          targetSession.practitioner,
      };
    }
    return {
      key,
      method: "PATCH",
      path: "sessions/" + session.sessionId,
      body: {
        expectedVersion: queue.version,
        status: action,
      },
      summary: actionHeading(action) + " for " + session.practitioner,
    };
  }

  async function execute(job: Intent) {
    setPendingSummary(job.summary);
    setPhase("saving");
    warn("");
    try {
      if (action === "CANCEL") {
        const res = await api<CancelResponse>(job.path, {
          method: job.method,
          body: job.body,
          key: job.key,
        });
        if (
          !item ||
          res.appointmentId !== item.appointmentId ||
          res.status !== "CANCELLED"
        ) {
          setPhase("unknown");
          focus(notice);
          return;
        }
        intent.current = null;
        setPhase("idle");
        changed();
        clearSensitive();
        dialog.current?.close();
        close();
        return;
      }

      if (action === "MOVE") {
        let headerStatus = "";
        const res = await api<MoveResult>(job.path, {
          method: job.method,
          body: job.body,
          key: job.key,
          onSuccess: (headers) => {
            headerStatus = headers.get("X-Appointment-Status")?.trim() ?? "";
          },
        });
        if (
          !item ||
          !res.appointmentId ||
          res.previousAppointmentId !== item.appointmentId ||
          res.sessionId !== String(job.body.sessionId) ||
          res.appointmentId === item.appointmentId ||
          res.version !== 1 || res.status !== "CONFIRMED" ||
          res.feePaise !== job.body.expectedFeePaise ||
          (typeof job.body.slotStart === "string"
            ? Date.parse(res.slotStart ?? "") !== Date.parse(job.body.slotStart) || res.tokenNumber != null
            : !res.tokenNumber || res.slotStart != null) ||
          !VALID_APPOINTMENT_STATUSES.includes(headerStatus)
        ) {
          setPhase("unknown");
          focus(notice);
          return;
        }
        intent.current = null;
        setMoveHeaderStatus(headerStatus);
        setMoveResult(res);
        if (targetSession) {
          setMoveTargetMeta({
            practitioner: targetSession.practitioner,
            startsAt: targetSession.startsAt,
            endsAt: targetSession.endsAt,
          });
        }
        setPhase("done");
        changed();
        focus(notice);
        return;
      }

      const res = await api<SessionStatusResponse>(job.path, {
        method: job.method,
        body: job.body,
        key: job.key,
      });
      if (
        res.sessionId !== session.sessionId ||
        res.status !== action ||
        typeof res.version !== "number"
      ) {
        setPhase("unknown");
        focus(notice);
        return;
      }
      intent.current = null;
      setPhase("idle");
      changed();
      clearSensitive();
      dialog.current?.close();
      close();
    } catch (e) {
      if (!isActive()) return;
      if (e instanceof ApiError) {
        if (
          e.code === "IN_PROGRESS" ||
          e.code === "RESOURCE_BUSY" ||
          e.status === 503
        ) {
          setPhase("unknown");
          focus(notice);
          return;
        }
        if (["KEY_REUSED", "KEY_EXPIRED"].includes(e.code)) {
          setPhase("escalate");
          focus(notice);
          return;
        }
        if (e.status === 409 || e.status === 422 || e.status === 400) {
          intent.current = null;
          setPhase("idle");
          warn(
            conflicts[e.code] ??
              "Change was rejected (" +
                e.code +
                "). Review the updated details before trying again.",
          );
          focus(notice);
          changed();
          if (action === "MOVE" && targetSession) {
            void loadAvailability(targetSession, selectedSlot);
          }
          return;
        }
      }
      setPhase("unknown");
      focus(notice);
    }
  }

  async function submit() {
    if (!online || submitting.current || !canConfirm) return;
    const job = buildIntent();
    if (!job) return;
    submitting.current = true;
    intent.current = job;
    try {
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

  const unresolvedCount = queue.items.filter((i) =>
    ["CONFIRMED", "CHECKED_IN", "IN_CONSULTATION"].includes(i.status),
  ).length;

  return (
    <dialog
      className="changes"
      ref={dialog}
      aria-labelledby="changes-title"
      onKeyDownCapture={(e) => {
        if (e.key === "Enter" && e.repeat) e.preventDefault();
      }}
      onCancel={(e) => {
        e.preventDefault();
        dismiss();
      }}
    >
      <div className="changes-title">
        <div>
          <div className="eyebrow">Session changes</div>
          <h2 id="changes-title">
            {phase === "done" && moveResult
              ? moveHeaderStatus && moveHeaderStatus !== "CONFIRMED"
                ? "Reschedule updated"
                : "Visit rescheduled"
              : actionHeading(action)}
          </h2>
        </div>
        {pending ? (
          <button
            type="button"
            className="soft"
            aria-label="Lock desk"
            onClick={handleLock}
          >
            <LockKeyhole size={18} />
          </button>
        ) : (
          <button
            type="button"
            className="soft"
            ref={closeBtn}
            aria-label="Close change dialog"
            onClick={dismiss}
          >
            <X size={20} />
          </button>
        )}
      </div>

      <div className="changes-body">
        {!online && (
          <div role="alert" className="notice bad">
            Offline. Reconnect before continuing.
          </div>
        )}

        {pending && (
          <div
            className={phase === "saving" ? "notice" : "notice bad"}
            role={phase === "saving" ? "status" : "alert"}
            tabIndex={-1}
            ref={notice}
          >
            <p>
              {phase === "saving"
                ? "Saving change…"
                : phase === "escalate"
                  ? "The previous request key can no longer be retried. Refresh to verify the current state before taking any further action."
                  : "Change status is uncertain. Edits are disabled until you retry the same request."}
            </p>
            {pendingSummary && <small>Pending action: {pendingSummary}</small>}
            {phase === "unknown" && (
              <button
                type="button"
                className="solid changes-full-btn"
                disabled={!online}
                onClick={() => void retrySameKey()}
              >
                Retry same action
              </button>
            )}
            {phase === "escalate" && (
              <button
                type="button"
                className="soft changes-full-btn"
                disabled={!online}
                onClick={() => {
                  intent.current = null;
                  setPhase("idle");
                  changed();
                  clearSensitive();
                  dialog.current?.close();
                  close();
                }}
              >
                Refresh and close
              </button>
            )}
          </div>
        )}

        {!pending && error && (
          <div className="notice bad" role="alert" tabIndex={-1} ref={notice}>
            {error}
          </div>
        )}

        {phase === "done" && moveResult && item ? (
          <div
            className="changes-receipt"
            role="status"
            tabIndex={-1}
            ref={notice}
          >
            {moveHeaderStatus && moveHeaderStatus !== "CONFIRMED" ? (
              <p>
                Current status:{" "}
                {visitLabels[moveHeaderStatus] ??
                  moveHeaderStatus.toLowerCase().replaceAll("_", " ")}
                . Review the queue before continuing.
              </p>
            ) : (
              <>
                <CheckCircle2 size={38} />
                <h3>
                  {moveResult.tokenNumber != null
                    ? "Token " + moveResult.tokenNumber
                    : moveResult.slotStart
                      ? time(moveResult.slotStart) + " IST"
                      : "Confirmed"}
                </h3>
              </>
            )}
            <strong>
              {item.displayName} · {item.localRef}
            </strong>
            {moveTargetMeta && (
              <small>
                {moveTargetMeta.practitioner} ·{" "}
                {dateLabel(moveTargetMeta.startsAt)} ·{" "}
                {moveResult.slotStart
                  ? time(moveResult.slotStart) + " IST"
                  : time(moveTargetMeta.startsAt) +
                    " – " +
                    time(moveTargetMeta.endsAt) +
                    " IST"}
              </small>
            )}
            <p>Consultation fee: {money(moveResult.feePaise)}</p>
            <div className="changes-ref-block">
              <small>New booking ID</small>
              <strong>{moveResult.appointmentId.slice(0,8).toUpperCase()}</strong>
              <details>
                <summary>Full booking IDs</summary>
                <code>{moveResult.appointmentId}</code>
                <small>Previous booking ID: {moveResult.previousAppointmentId}</small>
              </details>
            </div>
            <button
              type="button"
              className="solid changes-full-btn"
              onClick={dismiss}
            >
              Done
            </button>
          </div>
        ) : (
          <>
            {(action === "CANCEL" || action === "MOVE") && item && (
              <div className="changes-summary">
                <div>
                  <strong>{item.displayName}</strong>
                  <small>
                    {item.localRef} · {placeText(item)} ·{" "}
                    {visitLabels[item.status] ?? item.status}
                  </small>
                  <small>
                    {session.practitioner} · {dateLabel(session.startsAt)} ·{" "}
                    {time(session.startsAt)} – {time(session.endsAt)} IST
                  </small>
                </div>
                <span className="tag" data-status={item.status}>
                  {visitLabels[item.status] ?? item.status}
                </span>
              </div>
            )}

            {(action === "CANCEL" || action === "MOVE") && !item && (
              <div className="notice bad" role="alert">
                No visit selected for this action.
              </div>
            )}

            {action === "CANCEL" && item && (
              <div className="entry changes-form">
                <label htmlFor="changes-reason">
                  Cancellation reason
                  <select
                    id="changes-reason"
                    value={reason}
                    disabled={pending}
                    onChange={(e) =>
                      setReason(e.target.value as CancelReason | "")
                    }
                  >
                    {isCheckedIn ? (
                      <option value="LEFT_BEFORE_CALL">Left before call</option>
                    ) : (
                      <>
                        <option value="">Select a reason</option>
                        {CONFIRMED_REASONS.map((opt) => (
                          <option key={opt.value} value={opt.value}>
                            {opt.label}
                          </option>
                        ))}
                      </>
                    )}
                  </select>
                </label>
                <small>
                  {isCheckedIn
                    ? "Checked-in visits can only be cancelled when the patient left before being called."
                    : "Review the patient and visit details carefully before confirming cancellation."}
                </small>
              </div>
            )}

            {action === "MOVE" && item && (
              <div className="changes-move">
                <div className="entry changes-form">
                  <label htmlFor="changes-day">
                    New date (IST)
                    <input
                      id="changes-day"
                      type="date"
                      value={day}
                      disabled={pending}
                      onChange={(e) => {
                        const next = e.target.value;
                        setDay(next);
                        void loadDaySessions(next);
                      }}
                    />
                  </label>

                  <label htmlFor="changes-session">
                    New doctor and session
                    <select
                      id="changes-session"
                      value={targetSessionId}
                      disabled={pending || loadingDay}
                      onChange={(e) => {
                        const nextId = e.target.value;
                        setTargetSessionId(nextId);
                        setAvailability(undefined);
                        setSelectedSlot("");
                        warn("");
                        const found = daySessions.find(
                          (s) => s.sessionId === nextId,
                        );
                        if (found) void loadAvailability(found);
                      }}
                    >
                      <option value="">
                        {loadingDay
                          ? "Loading sessions…"
                          : daySessions.length === 0
                            ? "No eligible sessions on this date"
                            : "Select a session"}
                      </option>
                      {daySessions.map((s) => (
                        <option key={s.sessionId} value={s.sessionId}>
                          {s.practitioner} · {time(s.startsAt)} –{" "}
                          {time(s.endsAt)}
                          {s.mode === "TOKEN" ? " · Token" : ""}
                          {s.status !== "OPEN"
                            ? " · " + (sessionLabels[s.status] ?? s.status)
                            : ""}
                        </option>
                      ))}
                    </select>
                  </label>

                  {targetSession && targetSession.mode === "SLOT" && (
                    <label htmlFor="changes-slot">
                      New time (IST)
                      <select
                        id="changes-slot"
                        value={selectedSlot}
                        disabled={pending || loadingAvail || !availability}
                        onChange={(e) => {
                          setSelectedSlot(e.target.value);
                          warn("");
                        }}
                      >
                        <option value="">
                          {loadingAvail
                            ? "Checking times…"
                            : usableSlots.length === 0
                              ? "No available times"
                              : "Select a time"}
                        </option>
                        {usableSlots.map((slot) => (
                          <option key={slot} value={slot}>
                            {time(slot)} IST
                          </option>
                        ))}
                      </select>
                    </label>
                  )}
                </div>

                {targetSession && loadingAvail && (
                  <small role="status" className="changes-status-note">
                    <Clock3 size={15} /> Checking available times…
                  </small>
                )}

                {targetSession && !loadingAvail && !availability && !pending && (
                  <button
                    type="button"
                    className="soft"
                    disabled={!online}
                    onClick={() => void loadAvailability(targetSession)}
                  >
                    <RefreshCw size={16} />
                    Retry availability
                  </button>
                )}

                {targetSession && availability && (
                  <div className="changes-target-review" role="region" aria-label="New appointment">
                    <h3>New appointment</h3>
                    <dl className="changes-dl">
                      <div>
                        <dt>Doctor</dt>
                        <dd>{targetSession.practitioner}</dd>
                      </div>
                      <div>
                        <dt>Date</dt>
                        <dd>{dateLabel(targetSession.startsAt)}</dd>
                      </div>
                      <div>
                        <dt>Time</dt>
                        <dd>
                          {targetSession.mode === "SLOT"
                            ? selectedSlot
                              ? time(selectedSlot) + " IST"
                              : "Select a time"
                            : time(targetSession.startsAt) +
                              " – " +
                              time(targetSession.endsAt) +
                              " IST (Next available token)"}
                        </dd>
                      </div>
                      <div>
                        <dt>Consultation fee</dt>
                        <dd>{fee != null ? money(fee) : "Unavailable"}</dd>
                      </div>
                    </dl>
                    {availability.status !== "OPEN" ? (
                      <small className="changes-warn-text">
                        This session is{" "}
                        {(
                          sessionLabels[availability.status] ??
                          availability.status
                        ).toLowerCase()}
                        .
                      </small>
                    ) : targetSession.mode === "SLOT" &&
                      usableSlots.length === 0 ? (
                      <small className="changes-warn-text">
                        No unoccupied times are available in this session.
                      </small>
                    ) : !sameSessionSlot &&
                      availability.remainingCapacity <= 0 ? (
                      <small className="changes-warn-text">
                        This session has no remaining capacity.
                      </small>
                    ) : (
                      <small>
                        Not reserved until confirmed. Check-in is not preserved.
                      </small>
                    )}
                  </div>
                )}
              </div>
            )}

            {(action === "PAUSED" ||
              action === "OPEN" ||
              action === "CLOSED") && (
              <div className="changes-disruption">
                <div className="changes-summary">
                  <div>
                    <strong>{session.practitioner}</strong>
                    <small>
                      {dateLabel(session.startsAt)} · {time(session.startsAt)} –{" "}
                      {time(session.endsAt)} IST
                    </small>
                    <small>
                      Current status:{" "}
                      {sessionLabels[queue.status] ?? queue.status} ·{" "}
                      {queue.items.length} visits
                    </small>
                  </div>
                  <span className="tag" data-status={queue.status}>
                    {sessionLabels[queue.status] ?? queue.status}
                  </span>
                </div>

                <div className="changes-review-note">
                  <AlertTriangle size={18} />
                  <div>
                    {action === "PAUSED" && (
                      <p>
                        Pausing stops new bookings, check-ins, calls, and delay
                        updates. Active consultations can still be completed,
                        and visits can still be cancelled, rescheduled, or
                        marked no-show.
                        {unresolvedCount > 0 &&
                          " " +
                            unresolvedCount +
                            " visits remain in the queue for manual follow-up."}
                      </p>
                    )}
                    {action === "OPEN" && (
                      <p>
                        Resuming reopens bookings, check-ins, calls, and delay
                        updates if the doctor assignment is active with no
                        overlapping leave.
                      </p>
                    )}
                    {action === "CLOSED" && (
                      <p>
                        Closing this session is permanent and cannot be
                        reopened. All confirmed, checked-in, and active
                        consultations must be resolved first.
                        {unresolvedCount > 0 &&
                          " There are currently " +
                            unresolvedCount +
                            " unresolved visits in this session."}
                      </p>
                    )}
                  </div>
                </div>
              </div>
            )}
          </>
        )}
      </div>

      {phase === "idle" && (
        <div className="changes-footer">
          <button
            type="button"
            className="solid"
            disabled={!canConfirm}
            onClick={() => void submit()}
          >
            {confirmButtonLabel(action)}
          </button>
          <button
            type="button"
            className="soft"
            disabled={pending}
            onClick={dismiss}
          >
            Cancel
          </button>
        </div>
      )}
    </dialog>
  );
}
