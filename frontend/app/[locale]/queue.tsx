"use client";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  CheckCircle2,
  Clock3,
  LockKeyhole,
  Play,
  RefreshCw,
  UserCheck,
  UserX,
  X,
} from "lucide-react";
import type {
  DeskSession,
  QueueItem,
  QueueView,
} from "../../lib/api/generated/types";
import "./queue.css";
import Changes, { type ChangeAction } from "./changes";

type Props = {
  session: DeskSession;
  branch: string;
  base: string;
  csrf: string;
  doctor: boolean;
  owner: boolean;
  refresh: () => void;
  lock: () => void;
  changed: () => void;
  close: () => void;
  future?: boolean;
  arrival?: string;
  pay: () => void;
};

type VisitAction = "CHECK_IN" | "NO_SHOW" | "CALL_NEXT" | "COMPLETE";
type CommandBody =
  | { action: VisitAction; expectedVersion: number; appointmentId: string }
  | { action: "DELAY"; expectedVersion: number; delayMinutes: number };
type CommandResponse = { action: string; version: number; status: string };
type Intent = { body: CommandBody; key: string; summary: string };
type Review =
  | { action: VisitAction; item: QueueItem }
  | { action: "DELAY"; expectedVersion: number; delayMinutes: number };
type Phase = "idle" | "saving" | "unknown" | "escalate";

const time = (iso: string) =>
  new Date(iso).toLocaleTimeString("en-IN", {
    timeZone: "Asia/Kolkata",
    hour: "numeric",
    minute: "2-digit",
  });

const shiftMinutes = (iso: string, minutes: number) =>
  new Date(Date.parse(iso) + minutes * 60000).toISOString();

const visitLabels: Record<string, string> = {
  CONFIRMED: "Confirmed",
  CHECKED_IN: "Checked in",
  IN_CONSULTATION: "In consultation",
  COMPLETED: "Completed",
  NO_SHOW: "No-show",
};

const sessionLabels: Record<string, string> = {
  OPEN: "Open",
  PAUSED: "Paused",
  CLOSED: "Closed",
};

const conflicts: Record<string, string> = {
  QUEUE_CHANGED:
    "The next waiting patient changed. Review the updated queue before calling.",
  CONSULTATION_ACTIVE:
    "This doctor already has an active consultation. Complete it before calling another patient.",
  VERSION_CONFLICT:
    "This queue record changed. Review the refreshed queue before trying again.",
  SESSION_PAUSED: "This session is paused.",
  REVERSAL_REQUIRED:
    "Open Payments and ask the owner to verify a full refund before changing this visit.",
  SESSION_CLOSED: "This session is closed.",
  TOO_EARLY:
    "No-show can only be recorded after the scheduled time or token session end.",
  INVALID_TRANSITION:
    "That queue action is no longer valid for this visit. Review the updated queue.",
  NOT_FOUND: "This visit or session is no longer available in this branch.",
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

function placeText(item: QueueItem) {
  if (item.tokenNumber != null) return "Token " + item.tokenNumber;
  if (item.slotStart != null) return time(item.slotStart) + " IST";
  return "Unassigned place";
}

function delayedPlaceText(item: QueueItem, delayMinutes: number) {
  if (delayMinutes <= 0) return "";
  if (item.slotStart != null)
    return "Est. " + time(shiftMinutes(item.slotStart, delayMinutes)) + " IST";
  return "+" + delayMinutes + " min delay";
}

const confirmation: Record<CommandBody["action"], string> = {
  CHECK_IN: "Confirm arrival",
  CALL_NEXT: "Confirm next patient",
  COMPLETE: "Confirm visit finished",
  NO_SHOW: "Confirm absence",
  DELAY: "Confirm new delay",
};
function actionLabel(action: CommandBody["action"]) {
  switch (action) {
    case "CHECK_IN":
      return "Check in";
    case "NO_SHOW":
      return "No-show";
    case "CALL_NEXT":
      return "Call next";
    case "COMPLETE":
      return "Complete";
    case "DELAY":
      return "Update delay";
  }
}

function parseDelay(raw: string): number | null {
  const trimmed = raw.trim();
  if (!/^\d+$/.test(trimmed)) return null;
  const value = Number(trimmed);
  if (!Number.isInteger(value) || value < 0 || value > 1440) return null;
  return value;
}

function queueSignature(view: QueueView) {
  return [
    view.status,
    view.version,
    view.delayMinutes,
    ...view.items.map(
      (i) => i.appointmentId + ":" + i.status + ":" + i.version,
    ),
  ].join("|");
}

function summarizeState(view: QueueView, prefix: string) {
  const waiting = view.items.filter((i) => i.status === "CHECKED_IN").length;
  const active = view.items.find((i) => i.status === "IN_CONSULTATION");
  const nextUp = view.items.find((i) => i.status === "CHECKED_IN");
  const parts = [
    prefix.replace(/\.$/, ""),
    (sessionLabels[view.status] ?? view.status) + " session",
    waiting + " waiting",
    view.items.length + (view.items.length === 1 ? " visit" : " visits"),
  ];
  if (view.delayMinutes > 0) {
    parts.push(view.delayMinutes + " min delay");
  }
  if (active) {
    parts.push(
      "Active: " + active.displayName + " (" + placeText(active) + ")",
    );
  } else if (nextUp) {
    parts.push("Next: " + nextUp.displayName + " (" + placeText(nextUp) + ")");
  }
  return parts.join(". ") + ".";
}

type FocusTarget =
  | { kind: "ref"; ref: { current: HTMLElement | null } }
  | { kind: "element"; el: HTMLElement | null }
  | {
      kind: "post-action";
      action: CommandBody["action"];
      appointmentId?: string;
    };

export default function Queue({
  session,
  branch,
  base,
  csrf,
  doctor,
  owner,
  refresh,
  lock,
  changed,
  close,
  pay,
  arrival, future,
}: Props) {
  const requestedArrival = useRef(arrival);
  const [change, setChange] = useState<{
    action: ChangeAction;
    item?: QueueItem;
    view: QueueView;
  }>();
  const dialog = useRef<HTMLDialogElement>(null);
  const notice = useRef<HTMLDivElement>(null);
  const reviewBox = useRef<HTMLDivElement>(null);
  const closeBtn = useRef<HTMLButtonElement>(null);
  const callNextBtn = useRef<HTMLButtonElement>(null);
  const delayBtn = useRef<HTMLButtonElement>(null);
  const delayInputRef = useRef<HTMLInputElement>(null);
  const itemRefs = useRef<Map<string, HTMLLIElement>>(new Map());
  const reviewTrigger = useRef<HTMLElement | null>(null);
  const changeTrigger = useRef<HTMLElement | null>(null);
  const lifetime = useRef<AbortController | null>(null);
  const loadAbort = useRef<AbortController | null>(null);
  const loadSeq = useRef(0);
  const hasQueue = useRef(false);
  const lastSignature = useRef<string | null>(null);
  const submitting = useRef(false);
  const intent = useRef<Intent | null>(null);
  const delayVersion = useRef<number | null>(null);

  const [pendingSummary, setPendingSummary] = useState("");
  const [phase, setPhase] = useState<Phase>("idle");
  const [online, setOnline] = useState(() => navigator.onLine);
  const [queue, setQueue] = useState<QueueView>();
  const [loading, setLoading] = useState(true);
  const [error, warn] = useState("");
  const [announcement, setAnnouncement] = useState("");
  const [review, setReview] = useState<Review | null>(null);
  const [doctorInstructed, setDoctorInstructed] = useState(false);
  const [delayInput, setDelayInput] = useState("0");

  const pending = phase !== "idle";
  const isActive = () =>
    lifetime.current !== null && !lifetime.current.signal.aborted;

  const pendingFocus = useRef<FocusTarget | null>(null);
  function focus(ref: { current: HTMLElement | null }) {
    pendingFocus.current = { kind: "ref", ref };
  }
  function focusElement(el: HTMLElement | null) {
    pendingFocus.current = { kind: "element", el };
  }
  function focusAfterAction(
    action: CommandBody["action"],
    appointmentId?: string,
  ) {
    pendingFocus.current = { kind: "post-action", action, appointmentId };
  }

  useLayoutEffect(() => {
    const req = pendingFocus.current;
    if (!req) return;
    if (req.kind === "ref") {
      pendingFocus.current = null;
      const target = req.ref.current;
      if (target && !target.matches(":disabled")) {
        target.focus();
      }
      return;
    }
    if (req.kind === "element") {
      pendingFocus.current = null;
      const el = req.el;
      if (el && el.isConnected && !el.matches(":disabled")) {
        el.focus();
      } else if (closeBtn.current && !closeBtn.current.matches(":disabled")) {
        closeBtn.current.focus();
      }
      return;
    }
    if (pending || loading || !queue) return;
    pendingFocus.current = null;
    if (req.action === "DELAY") {
      if (delayBtn.current && !delayBtn.current.matches(":disabled")) {
        delayBtn.current.focus();
        return;
      }
      if (
        delayInputRef.current &&
        !delayInputRef.current.matches(":disabled")
      ) {
        delayInputRef.current.focus();
        return;
      }
    } else if (req.appointmentId) {
      const row = itemRefs.current.get(req.appointmentId);
      const rowBtn = row?.querySelector<HTMLButtonElement>(
        "button:not(:disabled)",
      );
      if (rowBtn) {
        rowBtn.focus();
        return;
      }
      if (
        (req.action === "CHECK_IN" || req.action === "COMPLETE") &&
        callNextBtn.current &&
        !callNextBtn.current.matches(":disabled")
      ) {
        callNextBtn.current.focus();
        return;
      }
      if (row) {
        row.focus();
        return;
      }
    }
    if (callNextBtn.current && !callNextBtn.current.matches(":disabled")) {
      callNextBtn.current.focus();
    } else if (closeBtn.current && !closeBtn.current.matches(":disabled")) {
      closeBtn.current.focus();
    }
  });

  function clearSensitive() {
    loadSeq.current += 1;
    loadAbort.current?.abort();
    loadAbort.current = null;
    hasQueue.current = false;
    lastSignature.current = null;
    reviewTrigger.current = null;
    changeTrigger.current = null;
    pendingFocus.current = null;
    intent.current = null;
    setQueue(undefined);
    setChange(undefined);
    setReview(null);
    setDoctorInstructed(false);
    setAnnouncement("");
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
    body?: object,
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
      signal: AbortSignal.any([signal, AbortSignal.timeout(8000)]),
    });
    if (signal.aborted) throw Error("closed");
    if ([401, 403, 404].includes(response.status)) {
      clearSensitive();
      lifetime.current?.abort();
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
    return data as T;
  }

  async function load(announce = false, confirmedPrefix?: string) {
    if (!isActive()) return;
    loadAbort.current?.abort();
    const requestController = new AbortController();
    loadAbort.current = requestController;
    const seq = ++loadSeq.current;
    const combined = AbortSignal.any([
      lifetime.current!.signal,
      requestController.signal,
    ]);
    const blocking = announce || !hasQueue.current;
    if (blocking) setLoading(true);
    try {
      const next = await api<QueueView>(
        "sessions/" + session.sessionId + "/queue",
        undefined,
        undefined,
        combined,
      );
      if (seq !== loadSeq.current || !isActive()) return;
      if (
        next.sessionId !== session.sessionId ||
        typeof next.version !== "number" ||
        typeof next.delayMinutes !== "number" ||
        !Array.isArray(next.items)
      ) {
        throw Error("shape");
      }
      hasQueue.current = true;
      setQueue(next);
      if (requestedArrival.current && !doctor) {
        const match = next.items.find(i => i.appointmentId === requestedArrival.current);
        requestedArrival.current = undefined;
        if (match?.status === "CONFIRMED" && next.status === "OPEN") {
          setReview({ action: "CHECK_IN", item: match });
          focus(reviewBox);
        } else setAnnouncement("Check the current visit status before checking in.");
      }
      warn((previous) =>
        previous.startsWith("Could not refresh") ? "" : previous,
      );
      if (delayVersion.current !== next.version || announce) {
        delayVersion.current = next.version;
        setDelayInput(String(next.delayMinutes));
      }
      const nextSig = queueSignature(next);
      const prevSig = lastSignature.current;
      lastSignature.current = nextSig;
      if (confirmedPrefix) {
        setAnnouncement(summarizeState(next, confirmedPrefix));
      } else if (announce) {
        setAnnouncement(summarizeState(next, "Queue refreshed"));
      } else if (prevSig !== null && prevSig !== nextSig) {
        setAnnouncement(summarizeState(next, "Queue updated"));
      }
    } catch {
      if (seq !== loadSeq.current || !isActive()) return;
      hasQueue.current = false;
      lastSignature.current = null;
      setQueue(undefined);
      warn("Could not refresh the queue. Check your connection and retry.");
    } finally {
      if (seq === loadSeq.current && isActive() && blocking) setLoading(false);
    }
  }

  useEffect(() => {
    const controller = new AbortController();
    lifetime.current = controller;
    const el = dialog.current!;
    el.showModal();
    closeBtn.current?.focus();
    queueMicrotask(() => {
      if (!controller.signal.aborted) void load();
    });
    function network() {
      setOnline(navigator.onLine);
    }
    window.addEventListener("online", network);
    window.addEventListener("offline", network);
    return () => {
      loadSeq.current += 1;
      loadAbort.current?.abort();
      controller.abort();
      el.close();
      window.removeEventListener("online", network);
      window.removeEventListener("offline", network);
    };
    // Each dialog is mounted for one authenticated branch and session.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!online || pending || review !== null || change) return;
    function poll() {
      if (document.visibilityState === "visible" && navigator.onLine) {
        void load();
      }
    }
    function onVisibility() {
      if (document.visibilityState === "visible" && navigator.onLine) {
        void load();
      }
    }
    const timer = setInterval(poll, 10000);
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [online, pending, review, change]);

  function openChange(action: ChangeAction, item?: QueueItem) {
    if (!queue || !canMutate) return;
    changeTrigger.current =
      document.activeElement instanceof HTMLElement
        ? document.activeElement
        : null;
    loadSeq.current++;
    loadAbort.current?.abort();
    setChange({ action, item, view: queue });
  }
  function openReview(next: Review) {
    if (pending || !online || review) return;
    reviewTrigger.current =
      document.activeElement instanceof HTMLElement
        ? document.activeElement
        : null;
    loadSeq.current += 1;
    loadAbort.current?.abort();
    warn("");
    setDoctorInstructed(false);
    setReview(next);
    focus(reviewBox);
  }

  function dismissReview() {
    const trigger = reviewTrigger.current;
    reviewTrigger.current = null;
    setReview(null);
    setDoctorInstructed(false);
    focusElement(trigger);
  }

  function buildIntent(selected: Review): Intent {
    const key = crypto.randomUUID();
    if (selected.action === "DELAY") {
      return {
        key,
        summary: "Update delay to " + selected.delayMinutes + " minutes",
        body: {
          action: "DELAY",
          expectedVersion: selected.expectedVersion,
          delayMinutes: selected.delayMinutes,
        },
      };
    }
    return {
      key,
      summary:
        actionLabel(selected.action) +
        " for " +
        selected.item.displayName +
        " (" +
        selected.item.localRef +
        ")",
      body: {
        action: selected.action,
        expectedVersion: selected.item.version,
        appointmentId: selected.item.appointmentId,
      },
    };
  }

  async function execute(job: Intent) {
    setPendingSummary(job.summary);
    setPhase("saving");
    warn("");
    try {
      const result = await api<CommandResponse>(
        "sessions/" + session.sessionId + "/queue",
        job.body,
        job.key,
      );
      if (
        result.action !== job.body.action ||
        result.version !== job.body.expectedVersion + 1 ||
        typeof result.status !== "string"
      ) {
        setPhase("unknown");
        focus(notice);
        return;
      }
      intent.current = null;
      reviewTrigger.current = null;
      setReview(null);
      setDoctorInstructed(false);
      setPhase("idle");
      if (job.body.action === "DELAY") {
        delayVersion.current = null;
        setDelayInput(String(job.body.delayMinutes));
      }
      focusAfterAction(
        job.body.action,
        "appointmentId" in job.body ? job.body.appointmentId : undefined,
      );
      setAnnouncement(job.summary + " confirmed.");
      hasQueue.current = false;
      setQueue(undefined);
      await load(false, job.summary + " confirmed.");
      if (isActive()) changed();
    } catch (e) {
      if (!isActive()) return;
      if (e instanceof ApiError) {
        if (e.code === "IN_PROGRESS" || e.code === "RESOURCE_BUSY") {
          setPhase("unknown");
          focus(notice);
          return;
        }
        if (["KEY_REUSED", "KEY_EXPIRED"].includes(e.code)) {
          setPhase("escalate");
          focus(notice);
          return;
        }
        if (
          e.status === 409 ||
          e.status === 422 ||
          e.status === 404 ||
          e.status === 400
        ) {
          intent.current = null;
          reviewTrigger.current = null;
          setReview(null);
          setDoctorInstructed(false);
          setPhase("idle");
          warn(
            conflicts[e.code] ??
              "Queue update was rejected. Review the refreshed queue before trying again.",
          );
          focus(notice);
          await load();
          if (isActive()) changed();
          return;
        }
      }
      setPhase("unknown");
      focus(notice);
    }
  }

  async function confirmReview() {
    if (!online || submitting.current || pending || !review) return;
    if (review.action === "CALL_NEXT" && !doctor && !doctorInstructed) return;
    submitting.current = true;
    try {
      const job = buildIntent(review);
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

  const items = queue?.items ?? [];
  const activeVisit = items.find((i) => i.status === "IN_CONSULTATION");
  const nextWaiting = items.find((i) => i.status === "CHECKED_IN");
  const waitingCount = items.filter((i) => i.status === "CHECKED_IN").length;
  const activeCount = items.filter(
    (i) => i.status === "IN_CONSULTATION",
  ).length;
  const confirmedCount = items.filter((i) => i.status === "CONFIRMED").length;
  const completedCount = items.filter((i) => i.status === "COMPLETED").length;
  const noShowCount = items.filter((i) => i.status === "NO_SHOW").length;
  const sessionStatus = queue?.status ?? session.status;
  const delayMinutes = queue?.delayMinutes ?? 0;
  const parsedDelay = parseDelay(delayInput);
  const canMutate =
    online && !pending && !review && !loading && queue !== undefined;
  const canCallNext =
    canMutate &&
    sessionStatus === "OPEN" &&
    !activeVisit &&
    nextWaiting !== undefined;
  const canEditDelay = canMutate && sessionStatus === "OPEN";
  const delayValid = parsedDelay !== null;
  const rowReview = review && (review.action === "CHECK_IN" || review.action === "NO_SHOW")
    ? review.item.appointmentId : undefined;
  const reviewPanel = !pending && review && (
            <div
              className="notice queue-review"
              role="region"
              aria-labelledby="queue-review-title"
              tabIndex={-1}
              ref={reviewBox}
            >
              <h3 id="queue-review-title">{confirmation[review.action]}</h3>
              {review.action === "DELAY" ? (
                <p>
                  Record a session delay of{" "}
                  <strong>{review.delayMinutes}</strong> minutes (currently{" "}
                  {delayMinutes} minutes). Original booking times and token
                  numbers stay unchanged.
                </p>
              ) : (
                <>
                  <p>
                    {review.action === "CHECK_IN" && (
                      <span>{session.practitioner} · {new Date(session.startsAt).toLocaleDateString("en-IN",
                        {timeZone:"Asia/Kolkata",dateStyle:"medium"})}<br /></span>
                    )}
                    <strong>{review.item.displayName}</strong> ·{" "}
                    {review.item.localRef} · {placeText(review.item)}
                    {delayMinutes > 0 &&
                      " (" + delayedPlaceText(review.item, delayMinutes) + ")"}
                  </p>
                  {review.action === "NO_SHOW" && (
                    <small>
                      Use this only if the patient did not arrive. This will not
                      free up the time or token for another patient.
                    </small>
                  )}
                  {review.action === "COMPLETE" && (
                    <small>
                      {doctor
                        ? "Confirm that the consultation has ended for this patient."
                        : "Only finish this visit if the doctor has confirmed the consultation is over."}
                    </small>
                  )}
                  {review.action === "CALL_NEXT" && !doctor && (
                    <label className="queue-review-check">
                      <input
                        type="checkbox"
                        checked={doctorInstructed}
                        onChange={(e) => setDoctorInstructed(e.target.checked)}
                      />
                      <span>
                        The doctor asked me to call this patient next.
                      </span>
                    </label>
                  )}
                </>
              )}
              <div className="queue-review-actions">
                <button
                  type="button"
                  className="solid"
                  disabled={
                    !online ||
                    (review.action === "CALL_NEXT" &&
                      !doctor &&
                      !doctorInstructed)
                  }
                  onClick={() => void confirmReview()}
                >
                  {confirmation[review.action]}
                </button>
                <button type="button" className="soft" onClick={dismissReview}>
                  Cancel
                </button>
              </div>
            </div>
          );

  return (
    <>
      <dialog
        className="queue"
        ref={dialog}
        aria-labelledby="queue-title"
        onKeyDownCapture={(e) => {
          if (e.key === "Enter" && e.repeat) e.preventDefault();
        }}
        onCancel={(e) => {
          e.preventDefault();
          if (review && !pending) {
            dismissReview();
            return;
          }
          dismiss();
        }}
      >
        <div className="queue-title">
          <div>
            <div className="eyebrow">
              {branch} · {doctor ? "Doctor view" : "Desk view"}
            </div>
            <h2 id="queue-title">{future ? "Appointments" : "Session queue"}</h2>
          </div>
          <div className="queue-head-actions">
            {!pending && (
              <button
                type="button"
                className="soft"
                aria-label="Refresh queue"
                disabled={!online}
                onClick={() => {
                  reviewTrigger.current = null;
                  setReview(null);
                  setDoctorInstructed(false);
                  warn("");
                  void load(true);
                }}
              >
                <RefreshCw size={18} />
              </button>
            )}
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
                aria-label="Close queue"
                onClick={dismiss}
              >
                <X size={20} />
              </button>
            )}
          </div>
        </div>

        <div className="queue-body">
          <div className="queue-summary">
            <div>
              <strong>{session.practitioner}</strong>
              <small>
                {new Date(session.startsAt).toLocaleDateString("en-IN", {
                  weekday: "short",
                  day: "numeric",
                  month: "short",
                  year: "numeric",
                  timeZone: "Asia/Kolkata",
                })}{" "}
                · {time(session.startsAt)} – {time(session.endsAt)} IST
              </small>
              {delayMinutes > 0 && (
                <small className="queue-delay-note">
                  Delayed by {delayMinutes} min · Est.{" "}
                  {time(shiftMinutes(session.startsAt, delayMinutes))} –{" "}
                  {time(shiftMinutes(session.endsAt, delayMinutes))} IST
                </small>
              )}
            </div>
            <div className="queue-summary-meta">
              <span className="tag queue-status" data-status={sessionStatus}>
                {sessionLabels[sessionStatus] ?? sessionStatus}
              </span>
              {queue && (
                <small>
                  {waitingCount} waiting · {items.length} {items.length === 1 ? "visit" : "visits"}
                </small>
              )}
            </div>
          </div>

          <div className="queue-live" aria-live="polite" aria-atomic="true">
            {announcement}
          </div>

          {!online && (
            <div role="alert" className="notice bad">
              Offline. Reconnect before making queue changes.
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
                  ? "Saving queue update…"
                  : phase === "escalate"
                    ? "The previous queue request key can no longer be retried. Refresh to verify the current queue state before taking any further action."
                    : "Queue update status is uncertain. Edits are disabled until you retry the same request."}
              </p>
              {pendingSummary && (
                <small>Pending action: {pendingSummary}</small>
              )}
              {phase === "unknown" && (
                <button
                  type="button"
                  className="solid queue-retry"
                  disabled={!online}
                  onClick={() => void retrySameKey()}
                >
                  Retry same action
                </button>
              )}
              {phase === "escalate" && (
                <button
                  type="button"
                  className="soft queue-retry"
                  disabled={!online}
                  onClick={() => {
                    intent.current = null;
                    reviewTrigger.current = null;
                    setReview(null);
                    setDoctorInstructed(false);
                    hasQueue.current = false;
                    setQueue(undefined);
                    setPhase("idle");
                    focus(closeBtn);
                    void load(true);
                  }}
                >
                  Refresh queue state
                </button>
              )}
            </div>
          )}

          {!pending && error && (
            <div className="notice bad" role="alert" tabIndex={-1} ref={notice}>
              {error}
            </div>
          )}

          {!loading && !queue && !pending && (
            <button
              type="button"
              className="soft"
              disabled={!online}
              onClick={() => {
                warn("");
                void load(true);
              }}
            >
              Retry loading queue
            </button>
          )}

          {!rowReview && reviewPanel}

          {queue && (
            <>
              <dl className="queue-counts" aria-label="Queue status counts">
                <div data-highlight={waitingCount > 0 ? "true" : undefined}>
                  <dt>Waiting</dt>
                  <dd>{waitingCount}</dd>
                </div>
                <div data-highlight={activeCount > 0 ? "true" : undefined}>
                  <dt>Active</dt>
                  <dd>{activeCount}</dd>
                </div>
                <div>
                  <dt>Confirmed</dt>
                  <dd>{confirmedCount}</dd>
                </div>
                <div>
                  <dt>Completed</dt>
                  <dd>{completedCount}</dd>
                </div>
                {noShowCount > 0 && (
                  <div>
                    <dt>No-show</dt>
                    <dd>{noShowCount}</dd>
                  </div>
                )}
              </dl>
              {sessionStatus !== "CLOSED" && !doctor && (
                <div className="queue-disruption">
                  {sessionStatus === "PAUSED" && (
                    <p>
                      Session paused. Contact affected patients manually. Finish
                      active care before closing.
                    </p>
                  )}
                  {owner && (
                    <>
                      <button
                        type="button"
                        className="soft"
                        disabled={!canMutate}
                        onClick={() =>
                          openChange(
                            sessionStatus === "OPEN" ? "PAUSED" : "OPEN",
                          )
                        }
                      >
                        {sessionStatus === "OPEN"
                          ? "Pause session"
                          : "Resume session"}
                      </button>
                      <button
                        type="button"
                        className="soft"
                        disabled={!canMutate}
                        onClick={() => openChange("CLOSED")}
                      >
                        Close session
                      </button>
                    </>
                  )}
                </div>
              )}
              {(!future || activeVisit || nextWaiting) && <div className="queue-controls">
                <div
                  className="queue-call"
                  role="region"
                  aria-label="Next or active visit summary"
                >
                  <div>
                    <strong>
                      {activeVisit ? "Active consultation" : "Next waiting"}
                    </strong>
                    <small>
                      {activeVisit
                        ? activeVisit.displayName +
                          " · " +
                          activeVisit.localRef +
                          " · " +
                          placeText(activeVisit) +
                          (delayMinutes > 0
                            ? " (" +
                              delayedPlaceText(activeVisit, delayMinutes) +
                              ")"
                            : "")
                        : nextWaiting
                          ? nextWaiting.displayName +
                            " · " +
                            nextWaiting.localRef +
                            " · " +
                            placeText(nextWaiting) +
                            (delayMinutes > 0
                              ? " (" +
                                delayedPlaceText(nextWaiting, delayMinutes) +
                                ")"
                              : "")
                          : sessionStatus !== "OPEN"
                            ? "Session must be open to call next."
                            : "No checked-in patients waiting."}
                    </small>
                    {activeVisit && nextWaiting && (
                      <small className="queue-next-hint">
                        Next waiting: {nextWaiting.displayName} ·{" "}
                        {placeText(nextWaiting)}
                      </small>
                    )}
                  </div>
                  <button
                    type="button"
                    ref={callNextBtn}
                    className="solid"
                    disabled={!canCallNext}
                    onClick={() => {
                      if (nextWaiting) {
                        openReview({ action: "CALL_NEXT", item: nextWaiting });
                      }
                    }}
                  >
                    <Play size={16} />
                    Call next
                  </button>
                </div>

                <form
                  className="entry queue-delay"
                  onSubmit={(e) => {
                    e.preventDefault();
                    if (!canEditDelay || parsedDelay === null) return;
                    openReview({
                      action: "DELAY",
                      expectedVersion: queue.version,
                      delayMinutes: parsedDelay,
                    });
                  }}
                >
                  <label>
                    Session delay (minutes)
                    <input
                      ref={delayInputRef}
                      type="number"
                      min={0}
                      max={1440}
                      step={1}
                      inputMode="numeric"
                      value={delayInput}
                      disabled={!canEditDelay}
                      onChange={(e) => setDelayInput(e.target.value)}
                      required
                    />
                  </label>
                  <button
                    type="submit"
                    ref={delayBtn}
                    className="soft"
                    disabled={!canEditDelay || !delayValid}
                  >
                    <Clock3 size={16} />
                    Update delay
                  </button>
                </form>
              </div>}

              {items.length === 0 ? (
                <div className="queue-empty">
                  <p>No active visits in this session.</p>
                </div>
              ) : (
                <ol className="queue-list">
                  {items.map((item) => {
                    const est = delayedPlaceText(item, delayMinutes);
                    return (
                      <li
                        key={item.appointmentId}
                        ref={(node) => {
                          if (node) {
                            itemRefs.current.set(item.appointmentId, node);
                          } else {
                            itemRefs.current.delete(item.appointmentId);
                          }
                        }}
                        tabIndex={-1}
                        className="queue-item"
                        data-status={item.status}
                      >
                        <div className="queue-item-main">
                          <div className="queue-place">
                            <strong>{placeText(item)}</strong>
                            {est && <small>{est}</small>}
                          </div>
                          <div className="queue-patient">
                            <strong>{item.displayName}</strong>
                            <small>{item.localRef}</small>
                          </div>
                          <span
                            className="tag queue-status"
                            data-status={item.status}
                          >
                            {visitLabels[item.status] ?? item.status}
                          </span>
                        </div>

                        <div className="queue-actions">
                          {!doctor && item.paymentHint && (
                            <button
                              className="soft"
                              disabled={!canMutate}
                              onClick={pay}
                            >
                              {item.paymentHint === "Payment due" ? "Collect payment" : item.paymentHint}
                            </button>
                          )}
                          {!doctor && item.status === "CONFIRMED" && (
                            <>
                              <button
                                type="button"
                                className="solid"
                                disabled={
                                  !canMutate || sessionStatus !== "OPEN"
                                }
                                onClick={() =>
                                  openReview({ action: "CHECK_IN", item })
                                }
                              >
                                <UserCheck size={16} />
                                Check in
                              </button>
                              <button
                                type="button"
                                className="soft"
                                disabled={
                                  !canMutate ||
                                  sessionStatus === "CLOSED" ||
                                  !item.canNoShow
                                }
                                onClick={() =>
                                  openReview({ action: "NO_SHOW", item })
                                }
                              >
                                <UserX size={16} />
                                No-show
                              </button>
                            </>
                          )}
                          {!doctor &&
                            sessionStatus !== "CLOSED" &&
                            ["CONFIRMED", "CHECKED_IN"].includes(
                              item.status,
                            ) && (
                              <>
                                <button
                                  type="button"
                                  className="soft"
                                  disabled={!canMutate}
                                  onClick={() => openChange("MOVE", item)}
                                >
                                  Reschedule
                                </button>
                                <button
                                  type="button"
                                  className="soft"
                                  disabled={!canMutate}
                                  onClick={() => openChange("CANCEL", item)}
                                >
                                  Cancel visit
                                </button>
                              </>
                            )}
                          {item.status === "IN_CONSULTATION" && (
                            <button
                              type="button"
                              className="solid"
                              disabled={!canMutate}
                              onClick={() =>
                                openReview({ action: "COMPLETE", item })
                              }
                            >
                              <CheckCircle2 size={16} />
                              Complete
                            </button>
                          )}
                        </div>
                        {rowReview === item.appointmentId && reviewPanel}
                      </li>
                    );
                  })}
                </ol>
              )}
            </>
          )}

          {loading && !queue && <small role="status">Loading queue…</small>}
        </div>
      </dialog>
      {change && (
        <Changes
          session={session}
          queue={change.view}
          action={change.action}
          item={change.item}
          base={base}
          csrf={csrf}
          refresh={refresh}
          lock={handleLock}
          changed={() => {
            const message = change.action === "CANCEL" && change.item
              ? "Appointment cancelled for " + change.item.displayName + " · " + placeText(change.item)
              : undefined;
            if (message) setAnnouncement(message);
            void load(true, message);
            changed();
          }}
          close={() => {
            const trigger = changeTrigger.current;
            changeTrigger.current = null;
            setChange(undefined);
            focusElement(trigger);
          }}
        />
      )}
    </>
  );
}
