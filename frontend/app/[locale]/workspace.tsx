"use client";
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type ReactNode,
  type FormEvent,
} from "react";
import {
  LayoutDashboard,
  Activity as ActivityIcon,
  ArrowRight,
  CalendarDays,
  Users,
  Stethoscope,
  ShieldCheck,
  Cross,
  LogOut,
  LockKeyhole,
  ChevronLeft,
  ChevronRight,
  Building2,
  UserRound,
  Plus,
  Search,
  CalendarOff,
  Clock3,
} from "lucide-react";
import type {
  Summary,
  Item,
  ContextResponse,
  Account,
  Outcome,
  BranchProjection,
  DeskShellResponse,
  EngagementResponse,
  PatientSearchResponse,
  BranchTeam,
  AvailabilityResponse,
  InvitationIssuedResponse,
  ProvisionOrganizationResponse,
  TemplateResponse,
  GeneratedSessions,
  PractitionerResponse,
  PatientResponse,
  LeaveResponse,
} from "../../lib/api/generated/types";
import messages from "../../messages/en.json";
import "./workspace.css";
import Booking from "./booking";
import Queue from "./queue";
import { Payments, Receipt } from "./payments";
import { Wallet } from "lucide-react";

const { shell } = messages;

type Access = { ctx: ContextResponse; token: string; refresh: () => void };
type Props = Access & {
  active?: BranchProjection;
  lock: () => void;
  logout: () => void;
  switchBranch: (branch: BranchProjection) => void;
};
type Payload = Record<string, unknown>;
type Fields = Record<string, string>;
const dayOf = (d: Date) =>
  new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Kolkata" }).format(d);
const clock = (s: string) =>
  new Date(s).toLocaleTimeString("en-IN", {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "Asia/Kolkata",
  });
const reasons: Record<string, string> = {
  VERSION_CONFLICT:
    "This record changed. Refresh and check the latest version.",
  PRACTITIONER_UNAVAILABLE:
    "This doctor is unavailable during those hours. Choose a different time.",
  STEP_UP_REQUIRED: "Sign in again to confirm this action.",

  INVITATION_INVALID:
    "This invitation is invalid, expired or intended for another account.",
  BRANCH_EXISTS: "This branch code is already in use.",
  APPLICATION_EXISTS:
    "A request already exists. Refresh your account to see its status.",
  LAST_OWNER_PROTECTED:
    "Appoint another owner and wait for acceptance before leaving.",
  PRACTITIONER_EXISTS:
    "This registration or account already exists. Verify the existing record.",
  RATE_LIMITED: "Too many requests. Wait a minute and try again.",
  FORBIDDEN_CAPABILITY:
    "Your account does not have permission for this action.",
  ROLE_CHANGE_REQUIRES_TRANSFER:
    "This account already has a different branch role.",
  VALIDATION_ERROR: "Check the fields and try again.",
  NOT_FOUND: "This record is unavailable in the selected branch.",
  RESOURCE_BUSY: "Another operation is in progress. Retry the same request.",
  MFA_STRENGTH_INSUFFICIENT: "Sign in with a passkey to continue.",
};
function useClinic({ ctx, refresh }: Pick<Access, "ctx" | "refresh">) {
  const pending = useRef(new Map<string, string>());
  const uncertainPatient = useRef<string | null>(null);
  const firstAttempt = useRef(0);
  const [reconciling, setReconciling] = useState(false);
  const alive = useRef(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const running = useRef(false);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);
  const call = useCallback(
    async function call<T>(
      path: string,
      body?: Payload,
      signal?: AbortSignal,
    ): Promise<T> {
      const intent = JSON.stringify([path, body]);
      const headers: Record<string, string> = {};
      if (body) {
        headers["Content-Type"] = "application/json";
        headers["X-CSRF-Token"] = ctx.csrfToken;
        if (
          path.endsWith("/patients") &&
          uncertainPatient.current &&
          uncertainPatient.current !== intent
        )
          throw Error(
            "The previous registration is unconfirmed. Search for the patient and reconcile it before registering someone else.",
          );
        if (!path.endsWith("/search")) {
          const key = pending.current.get(intent) ?? crypto.randomUUID();
          pending.current.set(intent, key);
          headers["Idempotency-Key"] = key;
        }
      }
      const send = () =>
        fetch("/api/v1/" + path, {
          method: body ? "POST" : "GET",
          body: body ? JSON.stringify(body) : undefined,
          headers,
          cache: "no-store",
          signal,
        });
      const current = () => alive.current && !signal?.aborted;
      const registration = body && path.endsWith("/patients");
      const read = async (response: Response) => {
        if (!current()) throw Error("aborted");
        const payload = await response.json();
        if (!current()) throw Error("aborted");
        return payload;
      };
      const explicitRetry = registration && uncertainPatient.current === intent;
      let result: Response;
      let data;
      try {
        if (explicitRetry) throw Error("lookup");
        if (registration) firstAttempt.current = Date.now();
        result = await send();
        data = await read(result);
        if (
          registration &&
          (result.status >= 500 || data.error?.code === "IN_PROGRESS")
        )
          throw Error("lookup");
      } catch (error) {
        if (!registration || !current()) throw error;
        uncertainPatient.current = intent;
        setReconciling(true);
        const unresolved =
          "Registration unconfirmed. Search for the patient first. If absent, retry the same details. We will check again before sending.";
        try {
          const lookup = await fetch(
            "/api/v1/" +
              path.slice(0, -"patients".length) +
              "operations/lookup",
            {
              method: "POST",
              cache: "no-store",
              signal,
              headers: {
                "Content-Type": "application/json",
                "X-CSRF-Token": ctx.csrfToken,
              },
              body: JSON.stringify({
                operation: "patient.create",
                key: headers["Idempotency-Key"],
              }),
            },
          );
          if ([401, 403].includes(lookup.status) && current()) refresh();
          const receipt = await read(lookup);
          if (receipt.error?.code === "KEY_EXPIRED") throw Error("expired");
          const missing =
            lookup.status === 404 && receipt.error?.code === "NOT_FOUND";
          const elapsed = Date.now() - firstAttempt.current;
          if (elapsed < 0 || elapsed >= 86_400_000) throw Error("expired");
          const confirmed =
            lookup.ok && receipt.statusCode === 201 && receipt.patientId;
          if (!confirmed && !(missing && explicitRetry)) throw Error("unknown");
          result = await send();
          if ([401, 403].includes(result.status) && current()) refresh();
          data = await read(result);
          if (
            result.status !== 201 ||
            !data.patientId ||
            (confirmed && data.patientId !== receipt.patientId)
          )
            throw Error("unknown");
          uncertainPatient.current = null;
          setReconciling(false);
        } catch (failure) {
          if (failure instanceof Error && failure.message === "expired")
            throw Error(
              "Registration receipt expired. Ask a supervisor to reconcile it before continuing.",
            );
          throw Error(unresolved);
        }
      }
      if (!result.ok) {
        const code = data.error?.code;
        if (
          result.status === 401 ||
          code === "CSRF_INVALID" ||
          code === "SESSION_REVOKED"
        )
          refresh();
        if (result.status < 500 && code !== "IN_PROGRESS")
          pending.current.delete(intent);
        throw Error(
          reasons[code] ||
            "Unable to complete this request. Check your access and details.",
        );
      }
      pending.current.delete(intent);
      return data;
    },
    [ctx.csrfToken, refresh],
  );
  async function run(work: () => Promise<string | void>) {
    if (running.current) return;
    running.current = true;
    setBusy(true);
    setError("");
    setNote("");
    try {
      const message = await work();
      if (message) setNote(message);
    } catch (e) {
      setError(
        e instanceof Error && !(e instanceof TypeError)
          ? e.message
          : "Connection lost. Check the current status before changing your request.",
      );
    } finally {
      setBusy(false);
      running.current = false;
    }
  }
  return { call, run, busy, error, note, reconciling };
}
function Field({
  label,
  name,
  type = "text",
  optional = false,
  initial,
  min,
  max,
}: {
  label: string;
  name: string;
  type?: string;
  optional?: boolean;
  initial?: string;
  min?: number;
  max?: number;
}) {
  return (
    <label>
      {label}
      <input
        name={name}
        type={type}
        min={min}
        max={max}
        defaultValue={initial}
        required={!optional}
        autoComplete="off"
        step={name === "fee" ? "0.01" : undefined}
      />
    </label>
  );
}
function PatientPhone({ suggestion }: { suggestion?: string }) {
  const [phone, setPhone] = useState("");
  const input = useRef<HTMLInputElement>(null);
  return (
    <div className="patient-phone">
      <label>
        Phone
        <input ref={input} type="tel" name="phone" autoComplete="off"
          value={phone} onChange={(event) => setPhone(event.target.value)} />
      </label>
      {suggestion && (
        <button type="button" className="soft" style={{ visibility: phone ? "hidden" : "visible" }} disabled={!!phone} onClick={() => {
          setPhone(suggestion);
          input.current?.focus();
        }}>Use {suggestion}</button>
      )}
    </div>
  );
}
function Form({
  children,
  button,
  busy,
  onSave,
}: {
  children: ReactNode;
  button: string;
  busy: boolean;
  onSave: (f: Fields, form: HTMLFormElement) => void;
}) {
  return (
    <form
      className="entry"
      autoComplete="off"
      onSubmit={(e: FormEvent<HTMLFormElement>) => {
        e.preventDefault();
        onSave(
          Object.fromEntries(new FormData(e.currentTarget)) as Fields,
          e.currentTarget,
        );
      }}
    >
      {children}
      <button disabled={busy} className="solid">
        {button}
      </button>
    </form>
  );
}
export function Accept(props: Access) {
  const { run, call, busy, error, note } = useClinic(props);
  const [decline, setDecline] = useState(false);
  const [copied, setCopied] = useState(false);
  return (
    <details className="join" open={!!props.token}>
      <summary>Account & invitations</summary>
      <p>Share your account ID privately with the person inviting you.</p>
      <code>{props.ctx.accountId}</code>
      <button
        className="soft"
        onClick={() =>
          void navigator.clipboard
            .writeText(props.ctx.accountId)
            .then(() => setCopied(true))
            .catch(() => setCopied(false))
        }
      >
        {copied ? "Copied" : "Copy account ID"}
      </button>
      <Form
        busy={busy}
        button={decline ? "Confirm decline" : "Accept invitation"}
        onSave={(f) =>
          void run(async () => {
            await call(
              decline ? "account/invitations/decline" : "invitations/accept",
              {
                token: f.token.trim().split("#token=").pop(),
              },
            );
            if (decline) {
              setDecline(false);
              return "Invitation declined.";
            }
            props.refresh();
          })
        }
      >
        <Field
          label="Invitation link or code"
          type="password"
          name="token"
          initial={props.token}
        />
      </Form>
      <button
        className="soft"
        disabled={busy}
        onClick={() => setDecline(!decline)}
      >
        {decline ? "Cancel" : "Decline invitation"}
      </button>
      {note && <p role="status">{note}</p>}
      {error && <p role="alert">{error}</p>}
    </details>
  );
}
const tabs = {
  Overview: LayoutDashboard,
  Security: LockKeyhole,
  Schedule: CalendarDays,
  Patients: Users,
  Payments: Wallet,
  Doctors: Stethoscope,
  Team: ShieldCheck,
  Account: UserRound,
  Requests: Users,
  Organizations: Building2,
  Verification: ShieldCheck,
};
type Tab = keyof typeof tabs;
export default function Workspace(props: Props) {
  const { active, ctx } = props;
  const owner = active?.role === "OWNER";
  const platform = ctx.realm === "platform";
  const grants = ctx.platformCapabilities ?? [];
  const security = grants.some(
    (c) => c === "audit.read" || c === "sessions.revoke",
  );
  const choices: Tab[] = platform
    ? [
        "Overview",
        "Organizations",
        "Requests",
        "Verification",
        ...(security ? ["Security" as const] : []),
        "Account",
      ]
    : owner
      ? ["Schedule", "Patients", "Payments", "Doctors", "Team", "Account"]
      : active?.role === "DOCTOR"
        ? ["Schedule", "Account"]
        : ["Schedule", "Patients", "Payments", "Account"];
  const [billingSession, setBillingSession] = useState<DeskShellResponse["sessions"][number]>();
  const [tab, select] = useState<Tab>(
    props.token && !platform ? "Account" : choices[0],
  );
  return (
    <div className="workspace" data-platform={platform}>
      <header>
        <div className="logo">
          <span>
            <Cross size={22} strokeWidth={3} />
          </span>
          {shell.brand}
        </div>
        <div className="branch">
          {active ? (
            <>
              <Building2 size={18} />
              <select
                aria-label="Active branch"
                value={active.branchId}
                onChange={(e) => {
                  const chosen = ctx.availableBranches.find(
                    (b) => b.branchId === e.target.value,
                  );
                  if (chosen) props.switchBranch(chosen);
                }}
              >
                {ctx.availableBranches.map((b) => (
                  <option key={b.branchId} value={b.branchId}>
                    {b.displayName} · {shell.roles[b.role]}
                  </option>
                ))}
              </select>
            </>
          ) : (
            <>
              <ShieldCheck size={17} />
              {grants.length === 3 ? "Superadmin" : "Platform operator"}
            </>
          )}
        </div>
        <div className="tools">
          <button title="Lock desk" aria-label="Lock desk" onClick={props.lock}>
            <LockKeyhole size={18} />
          </button>
          <button onClick={props.logout}>
            <LogOut size={17} />
            Sign out
          </button>
        </div>
      </header>
      <div className="frame">
        <nav aria-label="Workspace">
          {choices.map((k) => {
            const Icon = tabs[k];
            return (
              <button
                key={k}
                aria-current={tab === k ? "page" : undefined}
                onClick={() => {
                  setBillingSession(undefined);
                  select(k);
                }}
              >
                <Icon size={19} />
                {k === "Organizations" ? "New clinic" : k}
              </button>
            );
          })}
          {active && (
            <div className="role">
              <ShieldCheck size={17} />
              {shell.roles[active.role]}
            </div>
          )}
        </nav>
        <div className="content">
          <Board
            key={tab + active?.branchId + active?.role}
            billingSession={billingSession}
            pay={(id) => {
              setBillingSession(id);
              select("Payments");
            }}
            navigate={select}
            {...props}
            tab={tab}
            owner={owner}
          />
        </div>
      </div>
    </div>
  );
}

function Board(
  props: Props & {
    billingSession?: DeskShellResponse["sessions"][number];
    pay: (id: DeskShellResponse["sessions"][number]) => void;
    tab: Tab;
    owner: boolean;
    navigate: (tab: Tab) => void;
  },
) {
  const { tab, active, owner } = props;
  const api = useClinic(props);
  const { call, run, busy, error, note } = api;
  const base = active
    ? "organizations/" + active.orgId + "/branches/" + active.branchId + "/"
    : "";
  const [date, setDate] = useState(() => dayOf(props.billingSession ? new Date(props.billingSession.startsAt) : new Date()));
  const [revision, bump] = useState(0);
  const [directory, setDirectory] = useState<EngagementResponse[]>([]);
  const [day, setDay] = useState<DeskShellResponse>();
  const [team, setTeam] = useState<BranchTeam>();
  const [trouble, report] = useState("");
  const [patients, setPatients] = useState<PatientSearchResponse>();
  const [search, setSearch] = useState("");
  const [view, setView] = useState("");
  const [booking, setBooking] =
    useState<DeskShellResponse["sessions"][number]>();
  const [queue, setQueue] = useState<DeskShellResponse["sessions"][number] | undefined>(
    tab === "Schedule" ? props.billingSession : undefined,
  );
  const [arrival, setArrival] = useState<string>();
  const [history, setHistory] = useState<{ patientId: string; visits: {
    id: string; doctor: string; day: string; slot: string | null; token: number | null;
    status: string; receipt: string | null; refunded: boolean; amount: number;
    method: string | null; collectedAt: string | null; refundReceipt: string | null;
  }[] }>();
  const scheduleTitle = useRef<HTMLHeadingElement>(null);
  const queueTrigger = useRef<HTMLButtonElement>(null);
  const bookingTrigger = useRef<HTMLButtonElement>(null);
  const [slots, setSlots] = useState<AvailabilityResponse>();
  const [secret, setSecret] = useState("");
  const [mode, setMode] = useState("SLOT");
  const [template, setTemplate] = useState("");
  const [target, setTarget] = useState("");
  const [practitioner, setPractitioner] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    const get = <T,>(url: string) => call<T>(base + url, undefined, signal);
    async function load() {
      try {
        if (
          (tab === "Schedule" && active?.role !== "DOCTOR") ||
          tab === "Doctors"
        ) {
          const doctors = await get<EngagementResponse[]>("engagements");
          if (!signal.aborted) setDirectory(doctors);
        }
        if (tab === "Schedule") {
          const sessions = await get<DeskShellResponse>("desk?day=" + date);
          if (!signal.aborted) setDay(sessions);
        }
        if (tab === "Team" || (owner && tab === "Schedule")) {
          const data = await get<BranchTeam>("team");
          if (!signal.aborted) setTeam(data);
        }
        if (!signal.aborted) report("");
      } catch (e) {
        if (!signal.aborted) {
          setDirectory([]);
          setDay(undefined);
          setTeam(undefined);
          report(e instanceof Error ? e.message : "Unable to load");
        }
      }
    }
    void load();
    return () => controller.abort();
  }, [tab, date, base, call, revision, owner, active?.role]);
  const reload = () => {
    setSlots(undefined);
    bump((r) => r + 1);
  };
  function shift(n: number) {
    const d = new Date(date + "T00:00Z");
    d.setUTCDate(d.getUTCDate() + n);
    changeDate(dayOf(d));
  }
  function changeDate(next: string) {
    if (next) {
      setDate(next);
      setDay(undefined);
      setSlots(undefined);
      reload();
    }
  }
  function action(
    label: string,
    key: string,
    icon: ReactNode = <Plus size={17} />,
  ) {
    return (
      <button
        disabled={busy}
        className={view === key ? "soft" : "solid"}
        onClick={() => {
          setView(view === key ? "" : key);
          setTarget("");
        }}
      >
        {icon}
        {view === key ? "Close" : label}
      </button>
    );
  }
  function form(
    button: string,
    children: ReactNode,
    submit: (f: Fields, form: HTMLFormElement) => Promise<string | void>,
  ) {
    return (
      <Form
        button={button}
        busy={busy}
        onSave={(f, element) => void run(() => submit(f, element))}
      >
        {children}
      </Form>
    );
  }
  const doctorSelect = (
    <label>
      Doctor
      <select name="engagementId" required defaultValue="">
        <option value="" disabled>
          Select doctor
        </option>
        {directory.map((d) => (
          <option key={d.engagementId} value={d.engagementId}>
            {d.displayName}
          </option>
        ))}
      </select>
    </label>
  );
  const dateTime = (
    <>
      <Field type="date" label="Date (IST)" name="date" initial={date} />
      <Field type="time" label="Starts" name="start" />
      <Field type="time" label="Ends" name="end" />
    </>
  );
  const times = (f: Fields) => ({
    startsAt: f.date + "T" + f.start + ":00+05:30",
    endsAt: f.date + "T" + f.end + ":00+05:30",
  });
  const account = <Field name="account" label="Recipient account ID" />;
  const refresh = () => {
    reload();
    setView("");
    setSlots(undefined);
  };
  function registration(registered?: (saved: PatientResponse) => void, phoneSuggestion?: string) {
    return form(
      api.reconciling
        ? "Check and retry registration"
        : registered
          ? "Save patient and continue"
          : "Save patient",
      <>
        <Field name="name" label="Full name" />
        <Field
          name="year"
          optional
          type="number"
          min={1900}
          max={new Date().getFullYear()}
          label="Birth year (optional)"
        />
        {registered ? (
          <PatientPhone suggestion={api.reconciling ? undefined : phoneSuggestion} />
        ) : (
          <Field name="phone" type="tel" optional label="Phone" />
        )}
        <Field name="reason" optional label="If no phone, give a reason" />
      </>,
      async (f) => {
        if (Boolean(f.phone) === Boolean(f.reason))
          throw Error("Enter a phone number or a reason for no phone.");
        const saved = await call<PatientResponse>(base + "patients", {
          displayName: f.name,
          phone: f.phone || null,
          birthYear: f.year ? Number(f.year) : null,
          noPhoneReason: f.reason || null,
        });
        if (registered) {
          registered(saved);
          return;
        }
        refresh();
        setPatients(undefined);
        return "Patient registered · " + saved.localRef;
      },
    );
  }
  async function find(q: string, cursor?: string | null) {
    setHistory(undefined);
    const result = await call<PatientSearchResponse>(base + "patients/search", {
      query: q,
      cursor,
    });
    setPatients(result);
    setSearch(q);
  }
  return (
    <>
      <div className="heading">
        <div>
          <div className="eyebrow">
            {active?.displayName || "Platform administration"}
          </div>
          <h1>
            {tab === "Schedule"
              ? owner
                ? "Clinic overview"
                : active?.role === "DOCTOR"
                  ? "My schedule"
                  : "Front desk"
              : tab === "Organizations"
                ? "Create an organization"
                : tab}
          </h1>
        </div>
        {tab === "Overview" && (
          <button
            className="solid"
            onClick={() => props.navigate("Organizations")}
          >
            <Plus size={18} />
            New clinic
          </button>
        )}
        {tab === "Schedule" && owner && action("Add session", "new")}
        {tab === "Patients" && action("Register patient", "patient")}
        {tab === "Team" && action("Invite staff", "invite")}
        {tab === "Doctors" && action("Register doctor", "register")}
      </div>
      {busy && <div role="status">Working…</div>}
      {(error || trouble) && (
        <div className="notice bad" role="alert">
          {error || trouble}{" "}
          {trouble && <button onClick={reload}>Retry</button>}
        </div>
      )}
      {note && (
        <div className="notice" role="status">
          {note}
        </div>
      )}
      {secret && (
        <div className="notice">
          Private invitation link · copy before leaving
          <input
            readOnly
            aria-label="Private invitation link"
            value={secret}
            onFocus={(e) => e.target.select()}
          />
          <button onClick={() => setSecret("")}>Hide link</button>
        </div>
      )}
      {tab === "Payments" &&
        active &&
        (owner || active.role === "RECEPTION") && (
          <Payments
            key={props.billingSession?.sessionId ?? "daily"}
            base={base}
            owner={owner}
            csrf={props.ctx.csrfToken}
            branch={active.displayName}
            refresh={props.refresh}
            lock={props.lock}
            initialSession={props.billingSession?.sessionId}
            initialDate={props.billingSession && dayOf(new Date(props.billingSession.startsAt))}
            back={props.billingSession && (() => props.navigate("Schedule"))}
          />
        )}
      {tab === "Account" && (
        <>
          {props.ctx.realm === "clinic" && <Accept {...props} />}
          <AccountCenter {...props} />
        </>
      )}
      {(tab === "Overview" || tab === "Verification" || tab === "Security") && (
        <PlatformPanel
          api={api}
          tab={tab}
          navigate={props.navigate}
          revision={revision}
        />
      )}
      {tab === "Requests" && <AccountCenter {...props} review />}
      {tab === "Schedule" && (
        <>
          {active?.role !== "RECEPTION" && (
          <div className="overview">
            <div>
              <span>
                {owner
                  ? "Doctors assigned"
                  : active?.role === "DOCTOR"
                    ? "My branches"
                    : "Doctors assigned"}
              </span>
              <strong>
                {active?.role === "DOCTOR"
                  ? props.ctx.availableBranches.filter(
                      (b) => b.role === "DOCTOR",
                    ).length
                  : day
                    ? directory.length
                    : "…"}
              </strong>
            </div>
            <div>
              <span>Sessions on this date</span>
              <strong>{day?.sessions.length ?? "…"}</strong>
            </div>
            <div>
              <span>Open sessions</span>
              <strong>
                {day?.sessions.filter((s) => s.status === "OPEN").length ?? "…"}
              </strong>
            </div>
          </div>
          )}
          {owner &&
            day &&
            team &&
            (!directory.length ||
              !day.sessions.length ||
              team.members.length < 2) && (
              <div className="panel">
                <h2>Set up your branch</h2>
                <ol className="setup-list">
                  <li>
                    {directory.length
                      ? "✓ Doctors assigned"
                      : "Connect a verified doctor"}
                  </li>
                  <li>
                    {day.sessions.length
                      ? "✓ Visits scheduled"
                      : "Set visiting hours for this date"}
                  </li>
                  <li>
                    {team.members.length > 1
                      ? "✓ Team connected"
                      : team.invitations.length
                        ? "Awaiting staff acceptance"
                        : "Invite a team member"}
                  </li>
                </ol>
                <div className="hub-actions">
                  <button
                    className="soft"
                    onClick={() => props.navigate("Doctors")}
                  >
                    Manage doctors
                  </button>
                  <button
                    className="soft"
                    onClick={() => props.navigate("Team")}
                  >
                    Manage team
                  </button>
                </div>
              </div>
            )}
          <div className="bar">
            <div className="picker">
              <button
                aria-label="Previous day"
                disabled={busy}
                onClick={() => shift(-1)}
              >
                <ChevronLeft />
              </button>
              <input
                aria-label="Schedule date"
                type="date"
                value={date}
                disabled={busy}
                onChange={(e) => changeDate(e.target.value)}
              />
              <button
                aria-label="Next day"
                disabled={busy}
                onClick={() => shift(1)}
              >
                <ChevronRight />
              </button>
            </div>
            <button
              className="soft"
              disabled={busy}
              onClick={() => changeDate(dayOf(new Date()))}
            >
              Today
            </button>
            {active?.role === "RECEPTION" && (
              <button
                className="solid"
                onClick={() => props.navigate("Patients")}
              >
                Find or register a patient
              </button>
            )}
            {owner && (
              <>
                {action("Weekly hours", "weekly", <Clock3 size={17} />)}
                {action("Leave", "leave", <CalendarOff size={17} />)}
              </>
            )}
          </div>
          {view && !directory.length && (
            <div className="notice">
              First connect a verified doctor in Doctors.
            </div>
          )}
          {!!directory.length &&
            (view === "new" || view === "weekly") &&
            form(
              view === "new" ? "Save session" : "Create weekly hours",
              <>
                {doctorSelect}
                {dateTime}
                {view === "weekly" && (
                  <Field
                    name="until"
                    type="date"
                    label="Repeat through (up to 90 days)"
                  />
                )}
                <label>
                  Booking mode
                  <select
                    value={mode}
                    onChange={(e) => setMode(e.target.value)}
                  >
                    <option value="SLOT">Time slots</option>
                    <option value="TOKEN">Serial tokens</option>
                  </select>
                </label>
                <Field
                  name="capacity"
                  type="number"
                  min={1}
                  max={500}
                  initial="20"
                  label="Patient limit"
                />
                {mode === "SLOT" && (
                  <Field
                    name="minutes"
                    type="number"
                    min={5}
                    max={240}
                    initial="15"
                    label="Minutes per slot"
                  />
                )}
                {view === "new" && (
                  <>
                    <Field
                      name="pause"
                      type="time"
                      optional
                      label="Break starts (optional)"
                    />
                    <Field
                      name="resume"
                      type="time"
                      optional
                      label="Break ends (optional)"
                    />
                  </>
                )}
              </>,
              async (f) => {
                const common = {
                  engagementId: f.engagementId,
                  mode,
                  capacity: Number(f.capacity),
                  slotMinutes: f.minutes ? Number(f.minutes) : null,
                };
                if (view === "weekly") {
                  const t = await call<TemplateResponse>(base + "templates", {
                    ...common,
                    weekday: (new Date(f.date + "T00:00Z").getUTCDay() + 6) % 7,
                    startTimeLocal: f.start,
                    endTimeLocal: f.end,
                  });
                  setTemplate(t.templateId);
                  const r = await call<GeneratedSessions>(
                    base + "templates/" + t.templateId + "/generate",
                    { fromDate: f.date, throughDate: f.until },
                  );
                  setTemplate("");
                  refresh();
                  changeDate(f.date);
                  return r.sessionIds.length + " sessions scheduled.";
                }
                if (Boolean(f.pause) !== Boolean(f.resume))
                  throw Error("Enter both break times.");
                await call(base + "sessions", {
                  ...common,
                  ...times(f),
                  breaks: f.pause
                    ? [times({ ...f, start: f.pause, end: f.resume })]
                    : [],
                });
                refresh();
                changeDate(f.date);
                return "Session saved.";
              },
            )}
          {template &&
            form(
              "Retry generation",
              <>
                <Field name="start" type="date" label="Template saved · from" />
                <Field name="end" type="date" label="Through" />
              </>,
              async (f) => {
                const result = await call<GeneratedSessions>(
                  base + "templates/" + template + "/generate",
                  { fromDate: f.start, throughDate: f.end },
                );
                setTemplate("");
                refresh();
                changeDate(f.start);
                return result.sessionIds.length + " sessions scheduled.";
              },
            )}
          {view === "leave" &&
            !!directory.length &&
            form(
              "Record leave",
              <>
                {doctorSelect}
                {dateTime}
                <Field name="reason" label="Reason" />
              </>,
              async (f) => {
                const result = await call<LeaveResponse>(base + "leave", {
                  practitionerId: directory.find(
                    (d) => d.engagementId === f.engagementId,
                  )?.practitionerId,
                  ...times(f),
                  reason: f.reason,
                });
                refresh();
                changeDate(f.date);
                return (
                  "Leave recorded. Sessions paused: " +
                  result.pausedSessionIds.length
                );
              },
            )}
          <div className="panel">
            <h2 ref={scheduleTitle} tabIndex={-1}>
              {date ? (
                <>
                  {date === dayOf(new Date()) && "Today · "}
                  {new Date(date + "T00:00Z").toLocaleDateString("en-IN", {
                    timeZone: "Asia/Kolkata", weekday: "long", day: "numeric",
                    month: "long", year: "numeric",
                  })}
                </>
              ) : "Choose a date"} <span>IST</span>
            </h2>
            <p className="schedule-help">
              {date > dayOf(new Date()) ? (
                active?.role === "DOCTOR" ? "Open Appointments to see upcoming visits." :
                  "Choose Book for a new visit. Open Appointments to change or cancel a visit."
              ) : active?.role === "DOCTOR" ? (
                "Use Queue to call the next patient, finish a visit or update a delay."
              ) : (
                <>
                  <strong>Book</strong> an appointment or open{" "}
                  <strong>Queue</strong> to check in a patient, change a booking
                  or record a payment.
                </>
              )}
            </p>
            {!day && !trouble && <p role="status">Loading sessions…</p>}
            {day && !day.sessions.length && (
              <div className="empty">
                <CalendarDays size={32} />
                No sessions scheduled for this date.
              </div>
            )}
            {day?.sessions.map((s) => (
              <div key={s.sessionId} className="schedule-session">
                <div className="row">
                  <strong>
                    {clock(s.startsAt)} – {clock(s.endsAt)}
                  </strong>
                  <div>
                    {s.practitioner}
                    <small>
                      {s.mode === "TOKEN" ? "Tokens" : "Appointments"} ·{" "}
                      {typeof s.remainingCapacity === "number"
                        ? s.remainingCapacity + " of " + s.capacity + " left"
                        : "Limit " + s.capacity}
                    </small>
                  </div>
                  <span className="tag">{s.status}</span>
                  {s.delayMinutes > 0 && (
                    <span className="tag">Delayed by {s.delayMinutes} min</span>
                  )}
                  <button
                    className={active?.role === "DOCTOR" ? "solid" : "soft"}
                    aria-haspopup="dialog"
                    disabled={busy}
                    aria-label={
                      (date > dayOf(new Date()) ? "Appointments · Queue for " : "Queue for ") + s.practitioner + " at " + clock(s.startsAt)
                    }
                    onClick={(e) => {
                      queueTrigger.current = e.currentTarget;
                      setQueue(s);
                    }}
                  >
                    {date > dayOf(new Date()) ? "Appointments" : "Queue"}
                  </button>
                  {(owner || active?.role === "RECEPTION") && (
                    <button
                      className="solid book-open"
                      disabled={
                        busy || s.status !== "OPEN" || !s.remainingCapacity
                      }
                      aria-label={
                        "Book with " +
                        s.practitioner +
                        " at " +
                        clock(s.startsAt)
                      }
                      onClick={(e) => {
                        bookingTrigger.current = e.currentTarget;
                        setBooking(s);
                      }}
                    >
                      {s.status === "OPEN" && s.remainingCapacity === 0
                        ? "Full"
                        : "Book"}
                    </button>
                  )}
                  {active?.role !== "DOCTOR" && (
                    <button
                      className="soft"
                      disabled={busy}
                      onClick={() =>
                        void run(async () =>
                          setSlots(
                            await call<AvailabilityResponse>(
                              base +
                                "sessions/" +
                                s.sessionId +
                                "/availability",
                            ),
                          ),
                        )
                      }
                    >
                      Availability
                    </button>
                  )}
                </div>
                {slots?.sessionId === s.sessionId && (
                  <div className="notice">
                    {slots.remainingCapacity} available ·{" "}
                    {slots.slotStarts.map(clock).join(" · ")}
                  </div>
                )}
              </div>
            ))}
          </div>
        </>
      )}

      {queue && active && (
        <Queue
          session={queue}
          future={date > dayOf(new Date())}
          arrival={arrival}
          pay={() => props.pay(queue)}
          doctor={active.role === "DOCTOR"}
          owner={owner}
          branch={active.displayName}
          base={base}
          csrf={props.ctx.csrfToken}
          refresh={props.refresh}
          lock={props.lock}
          changed={reload}
          close={() => {
            setArrival(undefined);
            setQueue(undefined);
            const trigger = queueTrigger.current;
            if (trigger?.isConnected && !trigger.disabled) trigger.focus();
            else scheduleTitle.current?.focus();
          }}
        />
      )}
      {booking && active && (owner || active.role === "RECEPTION") && (
        <Booking
          session={booking}
          checkIn={(id) => {
            queueTrigger.current = bookingTrigger.current;
            setBooking(undefined);
            setArrival(id);
            setQueue(booking);
          }}
          registering={busy}
          reconciling={api.reconciling}
          registration={(done, phoneSuggestion) => (
            <>
              {error && (
                <p className="notice bad" role="alert">
                  {error}
                </p>
              )}
              {registration(done, phoneSuggestion)}
            </>
          )}
          branch={active.displayName}
          base={base}
          csrf={props.ctx.csrfToken}
          refresh={props.refresh}
          lock={props.lock}
          changed={() => {
            setSlots(undefined);
            reload();
          }}
          close={() => {
            setBooking(undefined);
            const button = bookingTrigger.current;
            if (button?.disabled) {
              const row = button.parentElement;
              if (row) {
                row.tabIndex = -1;
                row.focus();
              }
            } else button?.focus();
          }}
        />
      )}
      {tab === "Patients" && (
        <>
          {view === "patient" && registration()}
          <div className="panel patient-search">
            <h2>
              <Search size={18} /> Find a patient
            </h2>
            {form(
              "Search",
              <Field label="Name, phone or patient ID" name="query" />,
              async (f) => {
                setPatients(undefined);
                await find(f.query.trim());
              },
            )}
            {patients && !patients.candidates.length && (
              <p>No matches in this branch.</p>
            )}
            {patients?.candidates.map((p) => (
              <div key={p.patientId}>
                <button className="row patient-result" disabled={busy}
                  aria-expanded={history?.patientId === p.patientId}
                  onClick={() => {
                    const open = history?.patientId === p.patientId;
                    setHistory(undefined);
                    if (!open) void run(async () => {
                      const data = await call<Pick<NonNullable<typeof history>, "visits">>(
                        base + "patients/visits", { patientId: p.patientId });
                      setHistory({ patientId: p.patientId, visits: data.visits });
                    });
                  }}>
                  <strong>{p.displayName}</strong>
                  <span>{p.localRef}</span>
                  <span>{p.birthYear ?? "Year unknown"}</span>
                  <span>{p.phoneMasked ?? "No phone"}</span>
                  <strong>{history?.patientId === p.patientId ? "Hide visits" : "View visits"}</strong>
                </button>
                {history?.patientId === p.patientId && (
                  <section aria-label="Recent visits" className="visit-history">
                    <strong>Recent visits at this branch · up to 20</strong>
                    {!history.visits.length && <p>No visits at this branch.</p>}
                    {history.visits.map((v) => (
                      <div className="row" key={v.id}>
                        <span>{new Date(v.day + "T00:00Z").toLocaleDateString("en-IN",
                          { timeZone: "Asia/Kolkata", dateStyle: "medium" })} · {v.slot ? clock(v.slot) : "Token " + v.token}</span>
                        <span>{v.doctor}</span>
                        <strong>{v.status.slice(0,1) + v.status.slice(1).toLowerCase().replaceAll("_"," ")}</strong>
                        {v.receipt && <Receipt disabled={busy} data={{
                          branch:active?.displayName ?? "", patient:p.displayName, patientId:p.localRef,
                          doctor:v.doctor, day:v.day, receipt:v.receipt, amount:v.amount,
                          method:v.method, collectedAt:v.collectedAt, refundReceipt:v.refundReceipt,
                        }}/>}
                      </div>
                    ))}
                  </section>
                )}
              </div>
            ))}
            {patients?.nextCursor && (
              <button
                className="soft"
                disabled={busy}
                onClick={() =>
                  void run(() => find(search, patients.nextCursor))
                }
              >
                Next results <ChevronRight size={16} />
              </button>
            )}
          </div>
        </>
      )}
      {tab === "Doctors" && (
        <>
          {view === "register" &&
            form(
              "Submit for verification",
              <>
                <Field name="name" label="Doctor name" />
                <Field name="council" label="Registration council" />
                <Field name="number" label="Registration number" />
              </>,
              async (f) => {
                const result = await call<PractitionerResponse>(
                  base + "practitioners",
                  {
                    displayName: f.name,
                    registrationAuthority: f.council,
                    registrationNumber: f.number,
                  },
                );
                setPractitioner(result.practitionerId);
                refresh();
                return (
                  "Awaiting verification. Doctor ID " +
                  result.practitionerId +
                  " · Version " +
                  result.version
                );
              },
            )}
          <div className="panel">
            <h2>Connect a verified doctor</h2>
            {form(
              "Connect doctor",
              <>
                <Field
                  key={practitioner}
                  initial={practitioner}
                  name="doctor"
                  label="Doctor ID"
                />
                <Field type="number" name="fee" label="Fee (₹)" min={0} />
                <label>
                  Default booking mode
                  <select name="mode">
                    <option value="SLOT">Time slots</option>
                    <option value="TOKEN">Serial tokens</option>
                  </select>
                </label>
              </>,
              async (f, el) => {
                await call(base + "engagements", {
                  practitionerId: f.doctor,
                  feePaise: Math.round(Number(f.fee) * 100),
                  defaultMode: f.mode,
                  branchIds: [active?.branchId],
                });
                el.reset();
                setPractitioner("");
                refresh();
                return "Doctor connected.";
              },
            )}
          </div>
          <div className="panel">
            <h2>Branch doctors</h2>
            {!directory.length && <p>No active doctors to show.</p>}
            {directory.map((d) => (
              <div key={d.engagementId} className="row">
                <strong>{d.displayName}</strong>
                <span>
                  {d.defaultMode === "SLOT" ? "Time slots" : "Serial tokens"}
                </span>
                <span>₹{(d.feePaise ?? 0) / 100}</span>
              </div>
            ))}
          </div>
        </>
      )}
      {tab === "Team" && (
        <>
          <details className="join">
            <summary>Add a branch</summary>
            <p>
              Requires ownership of every active branch and a recent passkey
              sign-in. Switch to the new branch to set weekly visiting hours.
            </p>
            <Form
              busy={busy}
              button="Create branch"
              onSave={(f) =>
                void run(async () => {
                  await call("account/branches", f);
                  props.refresh();
                })
              }
            >
              <Field name="name" label="Branch name" />
              <Field name="code" label="Unique branch code" />
            </Form>
          </details>
          <p>
            To transfer responsibility, invite the successor as an owner. Wait
            for acceptance, then leave from Account.
          </p>
          {view === "invite" &&
            form(
              "Create invitation",
              <>
                {account}
                <label>
                  Role
                  <select name="role">
                    <option value="RECEPTION">Reception</option>
                    <option value="DOCTOR">Doctor</option>
                    <option value="OWNER">Owner</option>
                  </select>
                </label>
              </>,
              async (f) => {
                const invite = await call<InvitationIssuedResponse>(
                  base + "invitations",
                  {
                    role: f.role,
                    branchIds: [active?.branchId],
                    intendedRecipientHint: f.account.trim(),
                  },
                );
                setSecret(
                  invite.token
                    ? location.origin + "/en#token=" + invite.token
                    : "",
                );
                refresh();
                return "Invitation created.";
              },
            )}
          <div className="panel">
            <h2>Pending invitations</h2>
            {team?.invitations.length === 0 && <p>No pending invitations.</p>}
            {team?.invitations.map((i) => (
              <div key={i.invitationId} className="row">
                <div>
                  {shell.roles[i.role]}
                  <small>{i.recipient}</small>
                </div>
                <button
                  className="soft"
                  disabled={busy}
                  onClick={() =>
                    void run(async () => {
                      const r = await call<InvitationIssuedResponse>(
                        base + "invitations",
                        {
                          role: i.role,
                          branchIds: [active?.branchId],
                          intendedRecipientHint: i.recipient,
                          resendOfInvitationId: i.invitationId,
                        },
                      );
                      setSecret(
                        r.token ? location.origin + "/en#token=" + r.token : "",
                      );
                      reload();
                      return "Previous invitation replaced.";
                    })
                  }
                >
                  Replace link
                </button>
                <button
                  disabled={busy}
                  onClick={() =>
                    void run(async () => {
                      if (!confirm("Revoke this invitation?")) return;
                      await call(
                        base + "invitations/" + i.invitationId + "/revoke",
                        { reason: "Owner cancelled" },
                      );
                      setSecret("");
                      reload();
                      return "Invitation revoked.";
                    })
                  }
                >
                  Revoke
                </button>
              </div>
            ))}
          </div>
          <div className="panel">
            <h2>Branch members</h2>
            {team?.members.map((m) => (
              <div key={m.membershipId}>
                <div className="row">
                  <div>
                    {shell.roles[m.role]}
                    {m.accountId === props.ctx.accountId ? " · You" : ""}
                    <small>{m.accountId}</small>
                  </div>
                  <button
                    disabled={busy}
                    onClick={() => setTarget(m.membershipId)}
                  >
                    Remove access
                  </button>
                </div>
                {target === m.membershipId &&
                  form(
                    "Confirm removal",
                    <Field
                      name="reason"
                      label="Reason for revoking this branch grant"
                    />,
                    async (f) => {
                      await call(
                        base + "members/" + m.membershipId + "/revoke",
                        {
                          scope: "BRANCH",
                          expectedVersion: m.version,
                          reason: f.reason,
                        },
                      );
                      if (m.accountId === props.ctx.accountId) props.refresh();
                      else reload();
                      return "Access removed.";
                    },
                  )}
              </div>
            ))}
          </div>
        </>
      )}
      {tab === "Organizations" && (
        <div className="panel">
          <h2>New clinic</h2>
          {form(
            "Create organization",
            <>
              <Field name="name" label="Organization" />
              <Field name="branch" label="First branch" />
              <Field name="code" label="Branch code" />
              <Field name="owner" label="Owner name" />
              {account}
            </>,
            async (f, el) => {
              const r = await call<ProvisionOrganizationResponse>(
                "platform/organizations",
                {
                  displayName: f.name,
                  timezone: "Asia/Kolkata",
                  initialBranch: { displayName: f.branch, code: f.code },
                  entitlements: { appointmentsEnabled: true },
                  initialOwner: {
                    displayName: f.owner,
                    intendedRecipientHint: f.account.trim(),
                  },
                },
              );
              el.reset();
              setSecret(r.redeemUrl ? location.origin + r.redeemUrl : "");
              return "Clinic created · " + r.organizationId;
            },
          )}
        </div>
      )}
      {tab === "Verification" && (
        <div className="panel">
          <h2>Practitioner decision</h2>
          <p>
            Confirm the registration and account identity independently before
            approval.
          </p>
          {form(
            "Save decision",
            <>
              <Field name="doctor" label="Practitioner ID" />
              <Field
                name="version"
                type="number"
                min={1}
                label="Current version"
              />
              <Field
                name="account"
                label="Verified account ID (optional)"
                optional
              />
              <label>
                Decision
                <select name="decision" required defaultValue="">
                  <option value="" disabled>
                    Choose
                  </option>
                  <option value="VERIFIED">Verify</option>
                  <option value="SUSPENDED">Suspend</option>
                </select>
              </label>
            </>,
            async (f) => {
              const r = await call<PractitionerResponse>(
                "platform/practitioners/" +
                  encodeURIComponent(f.doctor) +
                  "/verify",
                {
                  status: f.decision,
                  expectedVersion: Number(f.version),
                  linkedAccountId: f.account || null,
                },
              );
              reload();
              return (
                r.displayName +
                " · " +
                r.verificationStatus +
                " · Version " +
                r.version
              );
            },
          )}
        </div>
      )}
    </>
  );
}

export function AccountCenter(
  props: Access & { compact?: boolean; review?: boolean },
) {
  const { ctx, refresh, compact, review } = props;
  const { call, run, busy, note, error } = useClinic(props);
  const [profile, update] = useState<Account>();
  const [failure, fail] = useState("");
  const [version, reload] = useState(0);
  const [pending, confirm] = useState("");
  const [invite, setInvite] = useState("");
  const platform = ctx.realm === "platform";
  useEffect(() => {
    const controller = new AbortController();
    void call<Account>("account", undefined, controller.signal)
      .then((r) => {
        if (!controller.signal.aborted) {
          update(r);
          fail("");
        }
      })
      .catch((e) => {
        if (!controller.signal.aborted) fail(e.message);
      });
    return () => controller.abort();
  }, [call, version]);
  const reset = () => {
    reload((v) => v + 1);
    confirm("");
  };
  const auth = (method: string) =>
    "/api/v1/auth/login?realm=" + ctx.realm + "&method=" + method;
  const ask = (
    id: string,
    label: string,
    warning: string,
    perform: () => Promise<string>,
  ) =>
    pending === id ? (
      <div className="confirm-box">
        <p>{warning}</p>
        <button
          disabled={busy}
          className="solid"
          onClick={() => void run(perform)}
        >
          Confirm {label.toLowerCase()}
        </button>{" "}
        <button className="soft" onClick={() => confirm("")}>
          Cancel
        </button>
      </div>
    ) : (
      <button className="soft" disabled={busy} onClick={() => confirm(id)}>
        {label}
      </button>
    );
  return (
    <div className="account-hub">
      {error || failure ? (
        <p role="alert" className="notice bad">
          {error || failure}
        </p>
      ) : (
        note && (
          <p className="notice" role="status">
            {note}
          </p>
        )
      )}
      {invite && (
        <div className="notice">
          <label>
            Private owner invitation · share once through a verified channel
            <input readOnly value={invite} onFocus={(e) => e.target.select()} />
          </label>
          <button onClick={() => setInvite("")}>Hide link</button>
        </div>
      )}
      {(!platform || review) && (
        <div className="panel">
          <div className="hub-title">
            <h2>{review ? "Requests to review" : "Getting started"}</h2>
            <button className="soft" onClick={reset}>
              Refresh
            </button>
          </div>
          {review && (
            <p>
              Verify the applicant’s identity and registration independently
              before approval.
            </p>
          )}
          {!profile && !failure && <p>Loading…</p>}
          {review && profile?.applications.length === 0 && (
            <p>No pending requests.</p>
          )}
          {profile?.applications.map((r) => (
            <div className="request-card" key={r.id}>
              <div className="eyebrow">
                {r.kind === "CLINIC" ? "Clinic" : "Doctor"} · {r.status}
              </div>
              <strong>{r.name}</strong>
              <p>
                {r.detail} · {r.reference}
              </p>
              {r.status === "APPROVED" && (
                <p>
                  {r.kind === "CLINIC"
                    ? "Open the owner invitation supplied by your reviewer. Accept it after signing in with a passkey."
                    : "Share your practitioner ID privately with the clinic arranging your visits."}
                </p>
              )}
              {r.resultId && r.kind === "DOCTOR" && <code>{r.resultId}</code>}
              {review && (
                <>
                  <code>{r.accountId}</code>
                  <div className="hub-actions">
                    {(["APPROVE", "DECLINE"] as const).map((choice) => (
                      <div key={choice}>
                        {ask(
                          r.id + choice,
                          choice === "APPROVE" ? "Approve" : "Decline",
                          choice === "DECLINE"
                            ? "Decline this application?"
                            : r.kind === "CLINIC"
                              ? "Create this clinic and issue a private invitation?"
                              : "Verify and link this professional registration?",
                          async () => {
                            const out = await call<Outcome>(
                              "account/requests/" + r.id + "/review",
                              { decision: choice },
                            );
                            if (out.redeemUrl)
                              setInvite(location.origin + out.redeemUrl);
                            reset();
                            return "Decision saved.";
                          },
                        )}
                      </div>
                    ))}
                  </div>
                </>
              )}
            </div>
          ))}
          {!review &&
            profile &&
            (["CLINIC", "DOCTOR"] as const).map((kind) =>
              profile.applications.some(
                (a) => a.kind === kind && a.status !== "DECLINED",
              ) ? null : (
                <details key={kind} className="setup-step">
                  <summary>
                    {kind === "CLINIC"
                      ? "Register a clinic or medical shop"
                      : "Create my doctor profile"}
                  </summary>
                  <p>
                    Submit for independent review. Access requires a separate
                    invitation.
                  </p>
                  <Form
                    busy={busy}
                    button="Send for review"
                    onSave={(fields, el) =>
                      void run(async () => {
                        await call("account/requests", { ...fields, kind });
                        el.reset();
                        reset();
                        return "Request submitted.";
                      })
                    }
                  >
                    <Field
                      name="name"
                      label={
                        kind === "CLINIC"
                          ? "Clinic or shop name"
                          : "Professional name"
                      }
                    />
                    <Field
                      name="detail"
                      label={
                        kind === "CLINIC"
                          ? "First branch name"
                          : "Registration authority"
                      }
                    />
                    <Field
                      name="reference"
                      label={
                        kind === "CLINIC" ? "Owner name" : "Registration number"
                      }
                    />
                  </Form>
                </details>
              ),
            )}
        </div>
      )}
      {!review && (
        <details open={!compact} className="join">
          <summary>Sign-in & security</summary>
          <p>
            Reauthenticate with your own account on the secure sign-in page.
          </p>
          <div className="hub-actions">
            <a
              className="soft"
              href={auth(ctx.mfaStrength === "standard" ? "setup" : "device")}
            >
              Add passkey
            </a>
            <a
              className="soft"
              href={auth(ctx.mfaStrength === "standard" ? "update" : "change")}
            >
              Change password
            </a>
            {!platform && ctx.mfaStrength === "phishing_resistant" && (
              <a className="soft" href={auth("codes")}>
                Set up authenticator
              </a>
            )}
          </div>
          <h2>Active sessions</h2>
          {profile?.sessions.map((s) => (
            <div className="request-card" key={s.id}>
              <strong>
                {s.current ? "This session" : "Other session"} ·{" "}
                {s.strength === "standard" ? "Authenticator" : "Passkey"}
              </strong>
              <p>Last active {new Date(s.active).toLocaleString("en-IN")}</p>
              {!s.current &&
                ask(
                  s.id,
                  "Sign out session",
                  "This will remove access from the other session.",
                  async () => {
                    await call("account/sessions/" + s.id + "/revoke", {});
                    reset();
                    return "Session signed out.";
                  },
                )}
            </div>
          ))}
          {!platform &&
            ctx.activeBranchId &&
            ask(
              "leave",
              "Leave branch",
              "This removes your access and signs you out. Owners must ensure another owner has accepted access first.",
              async () => {
                await call("account/leave", {});
                refresh();
                return "Branch access removed.";
              },
            )}
        </details>
      )}
    </div>
  );
}

function PlatformPanel({
  api,
  tab,
  navigate,
  revision,
}: {
  api: ReturnType<typeof useClinic>;
  tab: Tab;
  navigate: (tab: Tab) => void;
  revision: number;
}) {
  const { call, busy, run } = api;
  const security = tab === "Security",
    doctors = tab === "Verification";
  const view = security ? "security" : doctors ? "doctors" : "clinics";
  const [page, setPage] = useState(0);
  const [query, setQuery] = useState("");
  const [data, setData] = useState<Summary>();
  const [failure, setFailure] = useState("");
  const [selected, select] = useState<Item>();
  const [generation, update] = useState(0);
  const refresh = () => {
    setData(undefined);
    select(undefined);
    setFailure("");
    update((n) => n + 1);
  };
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    call<Summary>(
      "platform/overview?" +
        new URLSearchParams({ view, page: String(page), q: query }),
      undefined,
      signal,
    )
      .then((value) => {
        if (!signal.aborted) {
          setData(value);
          setFailure("");
          select(undefined);
        }
      })
      .catch(() => {
        if (!signal.aborted) {
          setData(undefined);
          setFailure(
            "Unable to load platform data. Check your access and try again.",
          );
        }
      });
    return () => controller.abort();
  }, [view, page, query, generation, revision, call]);
  if (failure)
    return (
      <div role="alert" className="notice bad">
        {failure}{" "}
        <button className="soft" onClick={refresh}>
          Retry
        </button>
      </div>
    );
  if (!data)
    return (
      <div role="status" className="notice">
        Loading platform data...
      </div>
    );
  const canChange = data.capabilities.includes("clinics.manage");
  const canEnd = data.capabilities.includes("sessions.revoke");
  const title = security
    ? "Active clinic accounts"
    : doctors
      ? "Doctor directory"
      : "Organizations";
  const action = (item: Item) =>
    security
      ? "End sessions"
      : doctors
        ? item.status === "VERIFIED"
          ? "Suspend"
          : "Reinstate"
        : item.status === "Active"
          ? "Pause"
          : "Restore";
  const apply = (item: Item) =>
    void run(async () => {
      const expectedVersion = item.version;
      try {
        if (doctors)
          await call("platform/practitioners/" + item.id + "/verify", {
            status: item.status === "VERIFIED" ? "SUSPENDED" : "VERIFIED",
            expectedVersion,
            linkedAccountId: null,
          });
        else
          await call("platform/controls/" + item.id, {
            action: security
              ? "revoke"
              : item.status === "Active"
                ? "pause"
                : "restore",
            expectedVersion,
          });
        return security
          ? "Clinic sessions ended."
          : doctors
            ? "Doctor status updated."
            : "Appointment access updated.";
      } finally {
        refresh();
      }
    });
  return (
    <>
      {tab === "Overview" && (
        <div className="platform-stats">
          <div className="panel">
            <Building2 />
            <strong>{data.organizations}</strong>
            <span>Organizations</span>
          </div>
          <div className="panel">
            <ActivityIcon />
            <strong>{data.branches}</strong>
            <span>Active branches</span>
          </div>
          <button className="panel" onClick={() => navigate("Verification")}>
            <Stethoscope />
            <strong>{data.verified}</strong>
            <span>
              Verified doctors <ArrowRight size={15} />
            </span>
          </button>
          <button className="panel" onClick={() => navigate("Requests")}>
            <Users />
            <strong>{data.pending}</strong>
            <span>
              Pending requests <ArrowRight size={15} />
            </span>
          </button>
        </div>
      )}
      {(!security || canEnd) && (
        <section className="panel platform-directory">
          <div className="platform-heading">
            <h2>{title}</h2>
            {tab === "Overview" && (
              <span className="tag">{data.paused} paused</span>
            )}
            <button className="soft" disabled={busy} onClick={refresh}>
              Refresh
            </button>
          </div>
          {security && (
            <p>
              Confirm the account ID with the clinic before ending access. Staff
              can sign in again.
            </p>
          )}
          {!security && (
            <form
              className="entry directory-filter"
              onSubmit={(e) => {
                e.preventDefault();
                setQuery(
                  String(new FormData(e.currentTarget).get("filter")).trim(),
                );
                setPage(0);
                refresh();
              }}
            >
              <input
                name="filter"
                type="search"
                aria-label={doctors ? "Search doctors" : "Search organizations"}
                maxLength={80}
                defaultValue={query}
                placeholder={
                  doctors
                    ? "Name or registration number"
                    : "Clinic or medical shop name"
                }
              />
              <button className="soft" disabled={busy}>
                <Search size={16} />
                Search
              </button>
              {query && (
                <button
                  className="soft"
                  type="button"
                  onClick={() => {
                    setQuery("");
                    setPage(0);
                    refresh();
                  }}
                >
                  Clear
                </button>
              )}
            </form>
          )}
          {!data.items.length && (
            <p className="empty">
              {security ? "No active clinic sessions." : "No matches found."}
            </p>
          )}
          {data.items.map((item) => (
            <div key={item.id}>
              <div className="row">
                <div>
                  <strong>{item.name}</strong>
                  <small>{item.detail}</small>
                  {doctors && (
                    <small>
                      ID {item.id} / Version {item.version}
                    </small>
                  )}
                </div>
                <span
                  className={
                    "tag" +
                    (["Paused", "SUSPENDED"].includes(item.status)
                      ? " paused"
                      : "")
                  }
                >
                  {security ? "Signed in" : item.status}
                </span>
                {(security
                  ? canEnd
                  : doctors
                    ? item.status !== "PENDING"
                    : canChange) && (
                  <button
                    className="soft"
                    disabled={busy}
                    aria-label={action(item) + " " + item.name}
                    onClick={() => select(item)}
                  >
                    {action(item)}
                  </button>
                )}
              </div>
              {selected?.id === item.id && (
                <div
                  className="notice platform-confirm"
                  role="group"
                  aria-label="Confirm action"
                >
                  <p>
                    {action(item)} {security ? "for " : ""}
                    {item.name}?
                  </p>
                  <p>
                    {security
                      ? "All clinic sessions for this account will end."
                      : doctors
                        ? item.status === "VERIFIED"
                          ? "New appointments with this doctor will be blocked."
                          : "Confirm you have rechecked this doctor's credentials."
                        : item.status === "Active"
                          ? "Appointment access will pause at every branch. Existing records will remain."
                          : "All branches will regain appointment access."}
                  </p>
                  <button
                    className="soft"
                    disabled={busy}
                    onClick={() => select(undefined)}
                  >
                    Cancel
                  </button>
                  <button
                    className="solid"
                    disabled={busy}
                    onClick={() => apply(item)}
                  >
                    Confirm {action(item).toLowerCase()}
                  </button>
                </div>
              )}
            </div>
          ))}
          {(page > 0 || data.more) && (
            <div className="platform-heading">
              <button
                className="soft"
                disabled={!page || busy}
                onClick={() => {
                  setPage(page - 1);
                  refresh();
                }}
              >
                Previous
              </button>
              <span>Page {page + 1}</span>
              <button
                className="soft"
                disabled={!data.more || busy}
                onClick={() => {
                  setPage(page + 1);
                  refresh();
                }}
              >
                Next
              </button>
            </div>
          )}
        </section>
      )}
      {security && data.capabilities.includes("audit.read") && (
        <section className="panel">
          <h2>Recent platform activity</h2>
          {data.activity.length === 0 && <p>No platform events yet.</p>}
          {data.activity.map((entry, i) => (
            <div className="row" key={i}>
              <div>
                <strong>{entry.action}</strong>
                <small>
                  {new Date(entry.time).toLocaleString("en-IN")} /{" "}
                  {entry.actor ?? "System"}
                </small>
              </div>
              <span className="tag">{entry.outcome}</span>
            </div>
          ))}
        </section>
      )}
    </>
  );
}
