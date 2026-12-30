"use client";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  CheckCircle2,
  Clock3,
  Search,
  X,
  UserRound,
  LockKeyhole,
} from "lucide-react";
import type {
  AvailabilityResponse,
  DeskSession,
  PatientCandidate,
  PatientSearchResponse,
  Receipt,
  Reserve,
  Visit,
} from "../../lib/api/generated/types";
import "./booking.css";

type Props = {
  session: DeskSession;
  registering: boolean;
  reconciling: boolean;
  registration: (done: (patient: PatientCandidate) => void, phone?: string) => React.ReactNode;
  branch: string;
  base: string;
  csrf: string;
  refresh: () => void;
  lock: () => void;
  changed: () => void;
  checkIn: (id: string) => void;
  close: () => void;
};
function Registration({
  render,
  phone,
  onSaved,
}: {
  render: Props["registration"];
  phone?: string;
  onSaved: (patient: PatientCandidate) => void;
}) {
  return render(onSaved, phone);
}
type Intent = { body: Reserve; key: string; created: number };
type Phase = "draft" | "saving" | "checking" | "unknown" | "escalate" | "done";
const unresolved = "clinic-appointment-unresolved";
const time = (iso: string) =>
  new Date(iso).toLocaleTimeString("en-IN", {
    timeZone: "Asia/Kolkata",
    hour: "numeric",
    minute: "2-digit",
  });
const money = (fee: number) =>
  new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    minimumFractionDigits: fee % 100 ? 2 : 0,
  }).format(fee / 100);
const conflicts: Record<string, string> = {
  SLOT_TAKEN: "That time was just booked. Choose another available time.",
  SLOT_PAST: "That time has passed. Choose a later time.",
  SPLIT_EXCEEDS_FEE:
    "The fixed split exceeds the consultation fee. Ask an owner to review payment settings.",
  FEE_CHANGED: "The fee changed. Review the new fee before confirming again.",
  SESSION_FULL: "This session is full. Choose another session on the schedule.",
  SESSION_ENDED: "This session has ended. Choose another session.",
  SESSION_PAUSED: "This session is paused. Check with the clinic.",
  SESSION_CLOSED: "This session is closed.",
  DUPLICATE_VISIT: "This patient already has an appointment in this session.",
  PRACTITIONER_UNAVAILABLE: "This doctor is no longer available.",
  INVALID_SLOT: "This time is no longer available. Choose another time.",
};
class ApiError extends Error {
  constructor(
    readonly code: string,
    readonly status: number,
  ) {
    super(code);
  }
}

function expired(created: number) {
  const age = Date.now() - created;
  return age < 0 || age > 86400000;
}

export default function Booking({
  session,
  registering,
  registration,
  reconciling,
  branch,
  base,
  csrf,
  refresh,
  lock,
  changed,
  checkIn,
  close,
}: Props) {
  const dialog = useRef<HTMLDialogElement>(null),
    search = useRef<HTMLInputElement>(null);
  const registerLink = useRef<HTMLElement>(null);
  const firstResult = useRef<HTMLButtonElement>(null),
    firstSlot = useRef<HTMLButtonElement>(null);
  const confirm = useRef<HTMLButtonElement>(null),
    notice = useRef<HTMLDivElement>(null);
  const lifetime = useRef<AbortController | null>(null);
  const submitting = useRef(false);
  const intent = useRef<Intent | null>(null);
  const [phase, setPhase] = useState<Phase>("draft");
  const [online, setOnline] = useState(() => navigator.onLine);
  const [patient, choose] = useState<PatientCandidate>();
  const [results, setResults] = useState<PatientSearchResponse>();
  const [history, setHistory] = useState<PatientSearchResponse[]>([]);
  const [term, setTerm] = useState("");
  const [searching, setSearching] = useState(false);
  const [source, setSource] = useState<Reserve["source"]>("WALK_IN");
  const [selected, pick] = useState("");
  const [availability, setAvailability] = useState<AvailabilityResponse>();
  const [error, warn] = useState("");
  const [loading, setLoading] = useState(true);
  const [visit, setVisit] = useState<Visit>();
  const [progress, setProgress] = useState("");
  const cancelled = progress === "CANCELLED";
  const [conflict, setConflict] = useState("");
  const [prior, markPrior] = useState(
    () => sessionStorage.getItem(unresolved) === "1",
  );
  const token = session.mode === "TOKEN";
  const fee = availability?.feePaise;
  const ready =
    availability?.status === "OPEN" &&
    availability.remainingCapacity > 0 &&
    typeof fee === "number" &&
    (token || availability.slotStarts.includes(selected)) &&
    conflict !== "DUPLICATE_VISIT";
  const pending = phase !== "draft" && phase !== "done";
  const isActive = () =>
    lifetime.current !== null && !lifetime.current.signal.aborted;
  const pendingFocus = useRef<{ current: HTMLElement | null } | null>(null);
  function focus(ref: { current: HTMLElement | null }) {
    pendingFocus.current = ref;
  }
  // Wait for React to commit the controls, even when rendering spans frames.
  useLayoutEffect(() => {
    const target = pendingFocus.current?.current;
    if (target && !target.matches(":disabled")) {
      pendingFocus.current = null;
      target.focus();
    }
  });
  function dismiss() {
    if (
      registering ||
      (reconciling && !patient) ||
      intent.current ||
      submitting.current
    )
      return;
    dialog.current?.close();
    close();
  }
  async function api<T>(
    path: string,
    body?: object,
    key?: string,
    signal = lifetime.current!.signal,
    onSuccess?: (headers: Headers) => void,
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
    if (
      response.status === 401 ||
      response.status === 403 ||
      (response.status === 404 && path !== "operations/lookup")
    ) {
      lifetime.current?.abort();
      refresh();
      throw Error("access");
    }
    const data = await response.json();
    if (signal.aborted) throw Error("closed");
    if (!response.ok)
      throw new ApiError(data.error?.code ?? "UNKNOWN", response.status);
    onSuccess?.(response.headers);
    return data;
  }
  async function load(signal = lifetime.current!.signal) {
    setLoading(true);
    setAvailability(undefined);
    pick("");
    try {
      const a = await api<AvailabilityResponse>(
        "sessions/" + session.sessionId + "/availability",
        undefined,
        undefined,
        signal,
      );
      if (
        a.sessionId !== session.sessionId ||
        a.mode !== session.mode ||
        typeof a.feePaise !== "number"
      )
        throw Error("quote");
      setAvailability(a);
    } catch {
      if (!signal.aborted)
        warn(
          "Could not refresh availability. Check your connection and retry.",
        );
    } finally {
      if (!signal.aborted) setLoading(false);
    }
  }
  useEffect(() => {
    const controller = new AbortController();
    lifetime.current = controller;
    const el = dialog.current!;
    el.showModal();
    search.current?.focus();
    queueMicrotask(() => {
      if (!controller.signal.aborted) void load(controller.signal);
    });
    function network() {
      setOnline(navigator.onLine);
    }
    window.addEventListener("online", network);
    window.addEventListener("offline", network);
    return () => {
      controller.abort();
      el.close();
      window.removeEventListener("online", network);
      window.removeEventListener("offline", network);
    };
    // Each panel is mounted for exactly one authenticated branch and session.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  async function find(cursor?: string | null) {
    if (searching || !online || term.trim().length < 2) return;
    const priorPage = cursor ? results : undefined;
    if (!cursor) setHistory([]);
    setSearching(true);
    warn("");
    setResults(undefined);
    try {
      const matches = await api<PatientSearchResponse>("patients/search", {
        query: term.trim(),
        cursor,
      });
      if (priorPage) setHistory((h) => [...h, priorPage]);
      setResults(matches);
      if (matches.candidates.length) focus(firstResult);
      else focus(registerLink);
    } catch (e) {
      if (isActive())
        warn(
          e instanceof ApiError && e.status === 429
            ? "Too many searches. Wait a minute and retry."
            : "Patient search failed. Check the details and retry.",
        );
    } finally {
      if (isActive()) setSearching(false);
    }
  }
  function clearIntent() {
    intent.current = null;
    sessionStorage.removeItem(unresolved);
  }
  function unknown(escalate = false) {
    setPhase(escalate ? "escalate" : "unknown");
    focus(notice);
  }
  async function reject(code: string) {
    clearIntent();
    setPhase("draft");
    setConflict(code);
    warn(
      conflicts[code] ??
        "Booking was rejected. Check the session and patient details.",
    );
    focus(notice);
    await load();
    if (isActive()) changed();
  }
  async function submit(job: Intent, receipt?: Receipt) {
    setPhase("saving");
    let current = "";
    const result = await api<Visit>(
      "appointments",
      job.body,
      job.key,
      undefined,
      (headers) => {
        current = headers.get("X-Appointment-Status") ?? "";
      },
    );
    if (
      ![
        "CONFIRMED",
        "CANCELLED",
        "CHECKED_IN",
        "IN_CONSULTATION",
        "COMPLETED",
        "NO_SHOW",
        "RESCHEDULED",
      ].includes(current) ||
      !result.appointmentId ||
      result.status !== "CONFIRMED" ||
      result.sessionId !== session.sessionId ||
      result.feePaise !== job.body.expectedFeePaise ||
      (receipt?.appointmentId &&
        receipt.appointmentId !== result.appointmentId) ||
      (token
        ? !result.tokenNumber
        : Date.parse(result.slotStart ?? "") !==
          Date.parse(job.body.slotStart ?? ""))
    ) {
      unknown(true);
      return;
    }
    clearIntent();
    setProgress(current);
    setVisit(result);
    setPhase("done");
    changed();
    focus(notice);
  }
  async function reconcile(job: Intent, manual: boolean) {
    setPhase("checking");
    if (expired(job.created)) {
      unknown(true);
      return;
    }
    try {
      const receipt = await api<Receipt>("operations/lookup", {
        operation: "appointment.create",
        key: job.key,
      });
      if (receipt.code && [409, 422].includes(receipt.statusCode)) {
        await reject(receipt.code);
        return;
      }
      if (receipt.statusCode !== 201 || !receipt.appointmentId) {
        unknown(true);
        return;
      }
      await submit(job, receipt);
    } catch (e) {
      if (!isActive()) return;
      if (
        manual &&
        e instanceof ApiError &&
        e.status === 404 &&
        e.code === "NOT_FOUND"
      ) {
        try {
          await submit(job);
          return;
        } catch (retry) {
          await handle(retry, job, false);
          return;
        }
      }
      unknown(
        e instanceof ApiError && ["KEY_EXPIRED", "KEY_REUSED"].includes(e.code),
      );
    }
  }
  async function handle(e: unknown, job: Intent, automatic: boolean) {
    if (!isActive()) return;
    if (e instanceof ApiError) {
      if (["KEY_REUSED", "KEY_EXPIRED"].includes(e.code)) {
        unknown(true);
        return;
      }
      if (conflicts[e.code] || e.status === 422) {
        await reject(e.code);
        return;
      }
    }
    if (automatic && navigator.onLine) await reconcile(job, false);
    else unknown();
  }
  async function send() {
    if (!navigator.onLine || submitting.current || prior) return;
    if (intent.current && phase !== "unknown") return;
    submitting.current = true;
    warn("");
    try {
      if (intent.current) {
        await reconcile(intent.current, true);
        return;
      }
      if (!patient || !ready || fee == null || phase !== "draft") return;
      const job: Intent = {
        created: Date.now(),
        key: crypto.randomUUID(),
        body: {
          patientId: patient.patientId,
          source,
          sessionId: session.sessionId,
          expectedFeePaise: fee,
          ...(token ? {} : { slotStart: selected }),
        },
      };
      sessionStorage.setItem(unresolved, "1");
      intent.current = job;
      try {
        await submit(job);
      } catch (e) {
        await handle(e, job, true);
      }
    } finally {
      submitting.current = false;
    }
  }
  return (
    <dialog
      className="booking"
      ref={dialog}
      aria-labelledby="booking-title"
      onKeyDownCapture={(e) => {
        if (e.key === "Enter" && e.repeat) e.preventDefault();
      }}
      onCancel={(e) => {
        e.preventDefault();
        dismiss();
      }}
    >
      <div className="book-title">
        <div>
          <div className="eyebrow">{branch}</div>
          <h2 id="booking-title">
            {cancelled
              ? "Booking cancelled"
              : visit
                ? progress === "CONFIRMED"
                  ? "Booking confirmed"
                  : "Booking updated"
                : phase === "escalate"
                  ? "Booking status unverified"
                  : "Book appointment"}
          </h2>
        </div>
        {pending || (reconciling && !patient) ? (
          <button className="soft" aria-label="Lock desk" onClick={lock}>
            <LockKeyhole size={18} />
          </button>
        ) : (
          <button
            className="soft"
            aria-label="Close booking"
            disabled={registering}
            onClick={dismiss}
          >
            <X size={20} />
          </button>
        )}
      </div>
      <div className="book-body">
        <div className="book-summary">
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
          </div>
          {fee != null && <strong>{money(fee)}</strong>}
        </div>
        {!online && (
          <div role="alert" className="notice bad">
            Offline. Reconnect before continuing.
          </div>
        )}
        {prior ? (
          <div className="notice bad">
            <p role="alert">
              An earlier booking was not confirmed on this desk. Ask a
              supervisor to reconcile it before making another booking.
            </p>
            <button
              className="soft"
              onClick={() => {
                sessionStorage.removeItem(unresolved);
                markPrior(false);
                focus(search);
              }}
            >
              Supervisor reconciliation complete
            </button>
          </div>
        ) : visit ? (
          <div
            className="book-receipt"
            role="status"
            tabIndex={-1}
            ref={notice}
          >
            {progress !== "CONFIRMED" && !cancelled ? (
              <p>
                Current status: {progress.toLowerCase().replaceAll("_", " ")}.
                Check the queue before continuing.
              </p>
            ) : cancelled ? (
              <p>
                This appointment was created and later cancelled. No place is
                reserved.
              </p>
            ) : (
              <>
                <CheckCircle2 size={40} />
                <h3>
                  {visit.tokenNumber
                    ? "Token " + visit.tokenNumber
                    : time(visit.slotStart!) + " IST"}
                </h3>
              </>
            )}
            <strong>
              {patient?.displayName} · {patient?.localRef}
            </strong>
            <p>
              {source === "PHONE" ? "Phone" : "Walk-in"} ·{" "}
              {money(visit.feePaise)}
            </p>
            <p>Booking ID{visit.appointmentId.length > 8 ? " · " + visit.appointmentId.slice(0,8).toUpperCase() : ""}</p>
            {visit.appointmentId.length > 8 ? (
              <details><summary>Full booking ID</summary><code>{visit.appointmentId}</code></details>
            ) : <code>{visit.appointmentId}</code>}
            {source === "WALK_IN" && progress === "CONFIRMED" &&
              new Date(session.startsAt).toLocaleDateString("en-IN", {timeZone:"Asia/Kolkata"}) ===
              new Date().toLocaleDateString("en-IN", {timeZone:"Asia/Kolkata"}) && (
                <button className="solid" onClick={() => {
                  dialog.current?.close();
                  checkIn(visit.appointmentId);
                }}>Check in now</button>
              )}
            <button className="soft" onClick={dismiss}>
              Done
            </button>
          </div>
        ) : pending ? (
          <div className="notice" role="status" tabIndex={-1} ref={notice}>
            <p>
              {phase === "saving"
                ? "Confirming booking…"
                : phase === "checking"
                  ? "Checking booking status…"
                  : phase === "escalate"
                    ? "Booking could not be verified. Ask a supervisor to reconcile it."
                    : "Booking unconfirmed. Check the original request before booking again."}
            </p>
            {phase === "unknown" && (
              <button
                className="solid"
                disabled={!online}
                onClick={() => void send()}
              >
                Check and retry same booking
              </button>
            )}
            {(phase === "unknown" || phase === "escalate") && (
              <>
                <p>
                  Do not create a duplicate. If the connection stays
                  unavailable, ask a supervisor for help.
                </p>
                <button
                  className="soft"
                  onClick={() => {
                    clearIntent();
                    dismiss();
                  }}
                >
                  Supervisor reconciliation complete
                </button>
              </>
            )}
          </div>
        ) : (
          <>
            {error && (
              <div
                className="notice bad"
                role="alert"
                tabIndex={-1}
                ref={notice}
              >
                {error}
              </div>
            )}
            {!loading && !availability && (
              <button
                className="soft"
                disabled={!online}
                onClick={() => {
                  warn("");
                  void load();
                }}
              >
                Retry availability
              </button>
            )}
            {!patient ? (
              <>
                <form
                  className="entry book-search"
                  onSubmit={(e) => {
                    e.preventDefault();
                    void find();
                  }}
                >
                  <label>
                    Find patient
                    <input
                      ref={search}
                      autoComplete="off"
                      type="search"
                      placeholder="Name, phone or patient ID"
                      minLength={2}
                      maxLength={100}
                      value={term}
                      readOnly={searching || registering}
                      onChange={(e) => {
                        setTerm(e.target.value);
                        setResults(undefined);
                        setHistory([]);
                      }}
                      required
                    />
                  </label>
                  <button
                    className="solid"
                    disabled={
                      registering ||
                      searching ||
                      !online ||
                      term.trim().length < 2
                    }
                  >
                    <Search size={16} />
                    Search
                  </button>
                </form>
                <div aria-live="polite">
                  {searching
                    ? "Searching…"
                    : results
                      ? results.candidates.length
                        ? "Select the right patient"
                        : "No match found. Check the details or register below."
                      : "Search within this branch. Confirm the patient even when a phone number matches."}
                </div>
                {(reconciling ||
                  (results &&
                    results.candidates.length === 0 &&
                    !history.length)) && (
                  <details className="book-register">
                    <summary ref={registerLink}>
                      {reconciling
                        ? "Check the previous registration"
                        : "Register a new patient"}
                    </summary>
                    <p>
                      Save the patient first, then confirm the booking.
                    </p>
                    <fieldset disabled={!online || registering || searching}>
                      <Registration
                        render={registration}
                        phone={/^\d{10}$/.test(term.trim()) ? term.trim() : undefined}
                        onSaved={(saved) => {
                          if (!isActive()) return;
                          choose({
                            patientId: saved.patientId,
                            localRef: saved.localRef,
                            displayName: saved.displayName,
                            birthYear: saved.birthYear,
                            phoneMasked: saved.phoneMasked,
                          });
                          setResults(undefined);
                          setTerm("");
                          warn("");
                          setConflict("");
                          focus(token ? confirm : firstSlot);
                        }}
                      />
                    </fieldset>
                    {registering && <p role="status">Saving patient…</p>}
                  </details>
                )}
                {results?.candidates.map((p, i) => (
                  <button
                    className="book-match"
                    ref={i === 0 ? firstResult : null}
                    key={p.patientId}
                    onClick={() => {
                      choose(p);
                      warn("");
                      setConflict("");
                      focus(token ? confirm : firstSlot);
                    }}
                  >
                    <UserRound size={18} />
                    <span>
                      <strong>{p.displayName}</strong>
                      <small>
                        {p.localRef} · {p.birthYear ?? "Year unknown"} ·{" "}
                        {p.phoneMasked ?? "No phone"}
                      </small>
                    </span>
                  </button>
                ))}
                {(history.length > 0 || results?.nextCursor) && (
                  <div className="book-pages">
                    {history.length > 0 && (
                      <button
                        type="button"
                        className="soft"
                        disabled={searching}
                        onClick={() => {
                          const prev = history[history.length - 1];
                          if (!prev) return;
                          setHistory((h) => h.slice(0, -1));
                          setResults(prev);
                          warn("");
                          focus(firstResult);
                        }}
                      >
                        Previous matches
                      </button>
                    )}
                    {results?.nextCursor && (
                      <button
                        type="button"
                        className="soft"
                        disabled={!online || searching}
                        onClick={() => void find(results.nextCursor)}
                      >
                        More matches
                      </button>
                    )}
                  </div>
                )}
              </>
            ) : (
              <>
                <div className="book-person">
                  <div>
                    <strong>{patient.displayName}</strong>
                    <small>
                      {patient.localRef} · {patient.birthYear ?? "Year unknown"}{" "}
                      · {patient.phoneMasked ?? "No phone"}
                    </small>
                  </div>
                  <button
                    className="soft"
                    onClick={() => {
                      choose(undefined);
                      pick("");
                      warn("");
                      setConflict("");
                      focus(search);
                    }}
                  >
                    Change patient
                  </button>
                </div>
                <fieldset className="book-source">
                  <legend>How did the patient book?</legend>
                  {(["WALK_IN", "PHONE"] as const).map((s) => (
                    <label key={s}>
                      <input
                        type="radio"
                        name="source"
                        checked={source === s}
                        onChange={() => setSource(s)}
                      />
                      {s === "WALK_IN" ? "Walk-in" : "Phone"}
                    </label>
                  ))}
                </fieldset>
                {availability &&
                  availability.remainingCapacity > 0 &&
                  availability.status === "OPEN" && (
                    <>
                      <h3>
                        <Clock3 size={18} />
                        {token ? "Next available token" : "Choose a time (IST)"}
                      </h3>
                      {!token && (
                        <div className="book-times">
                          {availability.slotStarts.map((slot, i) => (
                            <button
                              className="soft"
                              key={slot}
                              ref={i === 0 ? firstSlot : null}
                              aria-pressed={selected === slot}
                              onClick={() => {
                                pick(slot);
                                focus(confirm);
                              }}
                            >
                              {time(slot)}
                            </button>
                          ))}
                        </div>
                      )}
                    </>
                  )}
              </>
            )}
            <small role="status">
              {loading
                ? "Checking availability…"
                : availability
                  ? availability.remainingCapacity > 0 &&
                    availability.status === "OPEN"
                    ? availability.remainingCapacity +
                      " left · Nothing is reserved until you confirm"
                    : "No appointments left for these hours."
                  : ""}
            </small>
          </>
        )}
      </div>
      {!prior && patient && phase === "draft" && (
        <div className="book-footer">
          <div>
            <small>
              {source === "PHONE" ? "Phone" : "Walk-in"} ·{" "}
              {token
                ? "Next token"
                : selected
                  ? time(selected) + " IST"
                  : "Select a time"}
            </small>
            <strong>
              {fee == null ? "Checking fee" : money(fee) + " consultation"}
            </strong>
          </div>
          <button
            className="solid"
            disabled={!online || !ready}
            ref={confirm}
            onClick={() => void send()}
          >
            Confirm booking
          </button>
        </div>
      )}
    </dialog>
  );
}
