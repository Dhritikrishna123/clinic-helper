"use client";
import {
  useCallback,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
} from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  RefreshCw,
  RotateCcw,
  Save,
} from "lucide-react";
import type { EngagementResponse } from "../../lib/api/generated/types";
import "./finance-admin.css";

export type FinanceAdminProps = {
  view: "settings" | "report";
  base: string;
  csrf: string;
  refresh: () => void;
  branch: string;
};

type Timing = "BEFORE_CONSULTATION" | "AFTER_CONSULTATION" | "FLEXIBLE";
type Method = "CASH" | "UPI";
type SplitMode = "OFF" | "PERCENT" | "DOCTOR_FIXED" | "CLINIC_FIXED";
type Scope = "CLINIC" | "BRANCH" | "DOCTOR";
type Phase = "idle" | "saving" | "unknown" | "escalate";

type Split = {
  mode: SplitMode;
  value: number;
};

type Policy = {
  enabled: boolean;
  timing: Timing;
  methods: Method[];
  ownerOnly: boolean;
  allowAlternate: boolean;
  dual: boolean;
  evidence: boolean;
  split: Split;
};

type SettingsResponse = {
  version: number;
  clinic: Policy;
  branch: Partial<Policy>;
  doctors: Record<string, Split>;
};

type Totals = {
  practitioner: string;
  visits: number;
  completed: number;
  bookedPaise: number;
  outstandingPaise: number;
  collectedPaise: number;
  reversedPaise: number;
  netPaise: number;
  doctorPaise: number;
  clinicPaise: number;
  unallocatedPaise: number;
  unearnedPaise: number;
  reviewCount: number;
};

type ReportEntry = {
  id: string;
  action: string;
  method: string;
  amountPaise: number;
  postedAt: string;
  practitioner: string;
  collector: string;
};

type ReportResponse = {
  day: string;
  rows: Totals[];
  total: Totals;
  entries: ReportEntry[];
};

type SaveIntent = {
  key: string;
  summary: string;
  body: {
    expectedVersion: number;
    scope: Scope;
    values: Policy | Partial<Policy> | Split | null;
    engagementId?: string;
  };
};

class ApiError extends Error {
  constructor(
    readonly code: string,
    readonly status: number,
  ) {
    super(code);
  }
}

const DEFAULT_POLICY: Policy = {
  enabled: true,
  timing: "BEFORE_CONSULTATION",
  methods: ["CASH", "UPI"],
  ownerOnly: false,
  allowAlternate: false,
  dual: false,
  evidence: false,
  split: { mode: "OFF", value: 0 },
};

const TIMING_OPTIONS: Array<{ value: Timing; label: string; hint: string }> = [
  {
    value: "BEFORE_CONSULTATION",
    label: "Before consultation",
    hint: "Prompt reception at check-in and flag unpaid visits before call.",
  },
  {
    value: "AFTER_CONSULTATION",
    label: "After consultation",
    hint: "Prompt reception when consultation is completed.",
  },
  {
    value: "FLEXIBLE",
    label: "Flexible",
    hint: "Allow collection prompt at either check-in or completion.",
  },
];

const METHOD_OPTIONS: Array<{ value: Method; label: string }> = [
  { value: "CASH", label: "Cash (manual)" },
  { value: "UPI", label: "UPI (externally verified)" },
];

const SPLIT_OPTIONS: Array<{ value: SplitMode; label: string }> = [
  { value: "OFF", label: "Off (unallocated)" },
  { value: "PERCENT", label: "Doctor percentage (%)" },
  { value: "DOCTOR_FIXED", label: "Fixed doctor amount (INR)" },
  { value: "CLINIC_FIXED", label: "Fixed clinic retention (INR)" },
];

const ERROR_MESSAGES: Record<string, string> = {
  SECOND_OWNER_REQUIRED:
    "Assign two active owners before requiring separate approval.",
  INVALID_METHODS: "Keep at least one unique payment method.",
  STEP_UP_REQUIRED: "Sign in again to confirm owner finance changes.",
  SPLIT_EXCEEDS_FEE:
    "The fixed split exceeds the consultation fee. Ask an owner to review payment settings.",
  VERSION_CONFLICT:
    "Settings were updated elsewhere. Review the latest values before saving again.",
  STALE_VERSION:
    "Settings were updated elsewhere. Review the latest values before saving again.",
  FORBIDDEN_CAPABILITY:
    "Owner access across all active branches is required for this change.",
  VALIDATION_ERROR: "Check the entered settings values and try again.",
  IN_PROGRESS:
    "A save with this key is still in progress. Retry the same save or refresh.",
  RESOURCE_BUSY: "Another settings update is in progress. Retry the same save.",
  KEY_REUSED:
    "This idempotency key was already used for a different change. Refresh settings before trying again.",
  KEY_EXPIRED:
    "This save key expired. Refresh settings and review before trying again.",
};

const inrFormatter = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

function formatInr(paise: number): string {
  const sign = paise < 0 ? "-" : "";
  return sign + inrFormatter.format(Math.abs(paise) / 100);
}

function todayIst(): string {
  return new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Kolkata" }).format(
    new Date(),
  );
}

function shiftDay(day: string, delta: number): string {
  const parsed = Date.parse(day + "T00:00:00Z");
  if (Number.isNaN(parsed)) return todayIst();
  return new Date(parsed + delta * 86400000).toISOString().slice(0, 10);
}

function formatIstTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return (
    d.toLocaleTimeString("en-IN", {
      timeZone: "Asia/Kolkata",
      hour: "2-digit",
      minute: "2-digit",
    }) + " IST"
  );
}

function formatSplit(split: Split): string {
  switch (split.mode) {
    case "OFF":
      return "Off (no split)";
    case "PERCENT":
      return (
        (split.value / 100).toFixed(2).replace(/\.00$/, "") + "% to doctor"
      );
    case "DOCTOR_FIXED":
      return formatInr(split.value) + " fixed to doctor";
    case "CLINIC_FIXED":
      return formatInr(split.value) + " fixed to clinic";
  }
}

function computeWorkedExample(
  feePaise: number,
  split: Split,
  enabled: boolean,
): {
  doctorPaise: number;
  clinicPaise: number;
  unallocatedPaise: number;
  warning: string;
} {
  if (!enabled || feePaise <= 0) {
    return { doctorPaise: 0, clinicPaise: 0, unallocatedPaise: 0, warning: "" };
  }
  if (split.mode === "OFF") {
    return {
      doctorPaise: 0,
      clinicPaise: 0,
      unallocatedPaise: feePaise,
      warning: "",
    };
  }
  if (split.mode === "PERCENT") {
    if (split.value < 0 || split.value > 10000) {
      return {
        doctorPaise: 0,
        clinicPaise: 0,
        unallocatedPaise: feePaise,
        warning: "Percentage must be between 0% and 100%.",
      };
    }
    const doctorPaise = Math.floor((feePaise * split.value + 5000) / 10000);
    return {
      doctorPaise,
      clinicPaise: feePaise - doctorPaise,
      unallocatedPaise: 0,
      warning: "",
    };
  }
  if (split.value < 0 || split.value > feePaise) {
    return {
      doctorPaise: 0,
      clinicPaise: 0,
      unallocatedPaise: feePaise,
      warning: "Fixed amount cannot exceed the quoted fee.",
    };
  }
  if (split.mode === "DOCTOR_FIXED") {
    return {
      doctorPaise: split.value,
      clinicPaise: feePaise - split.value,
      unallocatedPaise: 0,
      warning: "",
    };
  }
  return {
    doctorPaise: feePaise - split.value,
    clinicPaise: split.value,
    unallocatedPaise: 0,
    warning: "",
  };
}

function splitToInputValue(split: Split): string {
  if (split.mode === "OFF") return "0";
  return (split.value / 100).toString();
}

function inputValueToSplit(mode: SplitMode, raw: string): Split | null {
  if (mode === "OFF") return { mode: "OFF", value: 0 };
  const trimmed = raw.trim();
  if (!trimmed) return null;
  const num = Number(trimmed);
  if (!Number.isFinite(num) || num < 0) return null;
  const scaled = Math.round(num * 100);
  if (mode === "PERCENT" && scaled > 10000) return null;
  return { mode, value: scaled };
}

function parseFeeInput(raw: string): number {
  const num = Number(raw.trim());
  if (!Number.isFinite(num) || num < 0) return 0;
  return Math.round(num * 100);
}

export function FinanceAdmin({
  view,
  base,
  csrf,
  refresh,
  branch,
}: FinanceAdminProps) {
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const requestApi = useCallback(
    async function requestApi<T>(
      path: string,
      options?: { body?: unknown; key?: string; signal?: AbortSignal },
    ): Promise<T> {
      const headers: Record<string, string> = {};
      const isWrite = options?.body !== undefined;
      if (isWrite) {
        headers["Content-Type"] = "application/json";
        headers["X-CSRF-Token"] = csrf;
      }
      if (options?.key) {
        headers["Idempotency-Key"] = options.key;
      }
      const timeout = AbortSignal.timeout(8000);
      const signal = options?.signal
        ? AbortSignal.any([options.signal, timeout])
        : timeout;

      const response = await fetch("/api/v1/" + base + path, {
        method: isWrite ? "POST" : "GET",
        headers,
        body: isWrite ? JSON.stringify(options?.body) : undefined,
        cache: "no-store",
        signal,
      });

      let payload: unknown = null;
      try {
        payload = await response.json();
      } catch {
        payload = null;
      }

      const code =
        typeof payload === "object" &&
        payload !== null &&
        "error" in payload &&
        typeof (payload as { error?: { code?: unknown } }).error?.code ===
          "string"
          ? (payload as { error: { code: string } }).error.code
          : "UNKNOWN";

      if (
        [401, 403, 404].includes(response.status) &&
        code !== "STEP_UP_REQUIRED"
      ) {
        refresh();
        throw new ApiError(
          code === "UNKNOWN" ? "ACCESS_DENIED" : code,
          response.status,
        );
      }
      if (!response.ok || payload === null) {
        throw new ApiError(code, response.status);
      }
      return payload as T;
    },
    [base, csrf, refresh],
  );

  if (view === "settings") {
    return (
      <FinanceSettingsView
        branch={branch}
        base={base}
        requestApi={requestApi}
      />
    );
  }
  return (
    <FinanceReportView branch={branch} base={base} requestApi={requestApi} />
  );
}

type RequestApiFn = <T>(
  path: string,
  options?: { body?: unknown; key?: string; signal?: AbortSignal },
) => Promise<T>;

function FinanceSettingsView({
  branch,
  base,
  requestApi,
}: {
  branch: string;
  base: string;
  requestApi: RequestApiFn;
}) {
  const headingId = useId();
  const sampleFeeId = useId();
  const doctorSelectId = useId();

  const [loading, setLoading] = useState(true);
  const [settings, setSettings] = useState<SettingsResponse | null>(null);
  const [engagements, setEngagements] = useState<EngagementResponse[]>([]);
  const [scope, setScope] = useState<Scope>("CLINIC");

  const [clinicDraft, setClinicDraft] = useState<Policy>(DEFAULT_POLICY);
  const [clinicSplitInput, setClinicSplitInput] = useState("0");

  const [branchDraft, setBranchDraft] = useState<Partial<Policy>>({});
  const [branchSplitInput, setBranchSplitInput] = useState("0");

  const [selectedDoctor, setSelectedDoctor] = useState("");
  const [doctorOverrideEnabled, setDoctorOverrideEnabled] = useState(false);
  const [doctorSplitDraft, setDoctorSplitDraft] = useState<Split>({
    mode: "OFF",
    value: 0,
  });
  const [doctorSplitInput, setDoctorSplitInput] = useState("0");

  const [sampleFeeInput, setSampleFeeInput] = useState("500");
  const [phase, setPhase] = useState<Phase>("idle");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const intentRef = useRef<SaveIntent | null>(null);
  const loadAbortRef = useRef<AbortController | null>(null);

  const hydrateFromSettings = useCallback(
    (data: SettingsResponse, engagementList: EngagementResponse[]) => {
      setSettings(data);
      setClinicDraft(data.clinic);
      setClinicSplitInput(splitToInputValue(data.clinic.split));

      setBranchDraft(data.branch);
      const branchSplit = data.branch.split ?? data.clinic.split;
      setBranchSplitInput(splitToInputValue(branchSplit));

      const firstEngId =
        selectedDoctor &&
        (engagementList.some((e) => e.engagementId === selectedDoctor) ||
          selectedDoctor in data.doctors)
          ? selectedDoctor
          : (engagementList[0]?.engagementId ??
            Object.keys(data.doctors)[0] ??
            "");
      setSelectedDoctor(firstEngId);

      const docSplit = firstEngId ? data.doctors[firstEngId] : undefined;
      const inheritedSplit = data.branch.split ?? data.clinic.split;
      setDoctorOverrideEnabled(docSplit !== undefined);
      const activeDocSplit = docSplit ?? inheritedSplit;
      setDoctorSplitDraft(activeDocSplit);
      setDoctorSplitInput(splitToInputValue(activeDocSplit));
    },
    [selectedDoctor],
  );

  const loadSettings = useCallback(async () => {
    loadAbortRef.current?.abort();
    const controller = new AbortController();
    loadAbortRef.current = controller;
    setLoading(true);
    setError("");
    try {
      const [settingsRes, engagementsRes] = await Promise.all([
        requestApi<SettingsResponse>("payments/settings", {
          signal: controller.signal,
        }),
        requestApi<EngagementResponse[]>("engagements", {
          signal: controller.signal,
        }),
      ]);
      if (controller.signal.aborted) return;
      setEngagements(engagementsRes);
      hydrateFromSettings(settingsRes, engagementsRes);
      return true;
    } catch (e) {
      if (controller.signal.aborted) return;
      if (e instanceof ApiError) {
        setError(
          ERROR_MESSAGES[e.code] ??
            "Could not load payment settings for this branch.",
        );
      } else {
        setError("Could not load payment settings. Check your connection.");
      }
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  }, [hydrateFromSettings, requestApi]);

  useEffect(() => {
    const timer = setTimeout(() => void loadSettings(), 0);
    return () => {
      clearTimeout(timer);
      loadAbortRef.current?.abort();
    };
    // Reload when branch base changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [base]);

  function handleDoctorChange(nextEngagementId: string) {
    setSelectedDoctor(nextEngagementId);
    if (!settings) return;
    const existing = settings.doctors[nextEngagementId];
    const inherited = settings.branch.split ?? settings.clinic.split;
    setDoctorOverrideEnabled(existing !== undefined);
    const active = existing ?? inherited;
    setDoctorSplitDraft(active);
    setDoctorSplitInput(splitToInputValue(active));
    const eng = engagements.find((e) => e.engagementId === nextEngagementId);
    if (eng?.feePaise != null && eng.feePaise >= 0) {
      setSampleFeeInput((eng.feePaise / 100).toString());
    }
  }

  function toggleMethod(list: Method[], method: Method): Method[] {
    if (list.includes(method)) {
      if (list.length <= 1) return list;
      return list.filter((m) => m !== method);
    }
    return [...list, method];
  }

  function setBranchFieldOverride<K extends keyof Policy>(
    field: K,
    override: boolean,
  ) {
    if (!settings) return;
    setBranchDraft((prev) => {
      const next = { ...prev };
      if (!override) {
        delete next[field];
        if (field === "split") {
          setBranchSplitInput(splitToInputValue(settings.clinic.split));
        }
      } else {
        next[field] = settings.clinic[field] as Policy[K];
        if (field === "split") {
          setBranchSplitInput(splitToInputValue(settings.clinic.split));
        }
      }
      return next;
    });
  }

  const effectivePolicy = useMemo<Policy>(() => {
    const basePolicy =
      scope === "CLINIC" ? clinicDraft : (settings?.clinic ?? DEFAULT_POLICY);
    if (scope === "CLINIC") return clinicDraft;
    const branchMerged: Policy = {
      enabled: branchDraft.enabled ?? basePolicy.enabled,
      timing: branchDraft.timing ?? basePolicy.timing,
      methods: branchDraft.methods ?? basePolicy.methods,
      ownerOnly: branchDraft.ownerOnly ?? basePolicy.ownerOnly,
      allowAlternate: branchDraft.allowAlternate ?? basePolicy.allowAlternate,
      dual: branchDraft.dual ?? basePolicy.dual,
      evidence: branchDraft.evidence ?? basePolicy.evidence,
      split: branchDraft.split ?? basePolicy.split,
    };
    if (scope === "BRANCH") return branchMerged;
    return {
      ...branchMerged,
      split: doctorOverrideEnabled ? doctorSplitDraft : branchMerged.split,
    };
  }, [
    branchDraft,
    clinicDraft,
    doctorOverrideEnabled,
    doctorSplitDraft,
    scope,
    settings,
  ]);

  const sampleFeePaise = parseFeeInput(sampleFeeInput);
  const worked = computeWorkedExample(
    sampleFeePaise,
    effectivePolicy.split,
    effectivePolicy.enabled,
  );

  async function executeSave(job: SaveIntent) {
    setPhase("saving");
    setError("");
    setNotice("");
    try {
      const receipt = await requestApi<{
        version: number;
        action: string;
        id: string;
      }>("payments/settings", {
        body: job.body,
        key: job.key,
      });
      if (
        receipt.action !== "SETTINGS" ||
        !receipt.id ||
        receipt.version !== job.body.expectedVersion + 1
      )
        throw new Error("Unconfirmed policy revision");
      intentRef.current = null;
      setPhase("idle");
      setNotice(job.summary + " Saved.");
      await loadSettings();
    } catch (e) {
      if (e instanceof ApiError) {
        if (e.code === "IN_PROGRESS" || e.code === "RESOURCE_BUSY") {
          setPhase("unknown");
          setError(ERROR_MESSAGES[e.code]);
          return;
        }
        if (e.code === "KEY_REUSED" || e.code === "KEY_EXPIRED") {
          setPhase("escalate");
          setError(ERROR_MESSAGES[e.code]);
          return;
        }
        if (e.status === 409) {
          intentRef.current = null;
          setPhase("idle");
          if (await loadSettings())
            setError(
              ERROR_MESSAGES[e.code] ??
                "Settings could not be applied. Review the current policy and try again.",
            );
          return;
        }
        if (
          e.status === 400 ||
          e.status === 422 ||
          e.status === 401 ||
          e.status === 403 ||
          e.status === 404
        ) {
          intentRef.current = null;
          setPhase("idle");
          setError(
            ERROR_MESSAGES[e.code] ??
              "Could not save settings. Check permissions and values.",
          );
          return;
        }
      }
      setPhase("unknown");
      setError(
        "Save outcome is uncertain due to a connection issue. Retry with the same key or refresh to verify.",
      );
    }
  }

  function handleSave() {
    if (!settings || phase !== "idle") return;
    setError("");
    setNotice("");

    if (scope === "CLINIC") {
      const parsedSplit = inputValueToSplit(
        clinicDraft.split.mode,
        clinicSplitInput,
      );
      if (!parsedSplit) {
        setError(
          "Enter a valid compensation value (0–100% or non-negative INR).",
        );
        return;
      }
      if (clinicDraft.methods.length === 0) {
        setError("At least one payment method must remain enabled.");
        return;
      }
      const nextPolicy: Policy = { ...clinicDraft, split: parsedSplit };
      const job: SaveIntent = {
        key: crypto.randomUUID(),
        summary: "Clinic payment defaults",
        body: {
          expectedVersion: settings.version,
          scope: "CLINIC",
          values: nextPolicy,
        },
      };
      intentRef.current = job;
      void executeSave(job);
      return;
    }

    if (scope === "BRANCH") {
      const sparse: Partial<Policy> = { ...branchDraft };
      if (sparse.methods !== undefined && sparse.methods.length === 0) {
        setError("At least one payment method must remain enabled.");
        return;
      }
      if (sparse.split !== undefined) {
        const parsedSplit = inputValueToSplit(
          sparse.split.mode,
          branchSplitInput,
        );
        if (!parsedSplit) {
          setError("Enter a valid branch compensation value.");
          return;
        }
        sparse.split = parsedSplit;
      }
      const job: SaveIntent = {
        key: crypto.randomUUID(),
        summary: "Branch settings for " + branch,
        body: {
          expectedVersion: settings.version,
          scope: "BRANCH",
          values: sparse,
        },
      };
      intentRef.current = job;
      void executeSave(job);
      return;
    }

    if (!selectedDoctor) {
      setError("Choose a doctor first.");
      return;
    }
    let doctorValues: Split | null = null;
    if (doctorOverrideEnabled) {
      const parsedSplit = inputValueToSplit(
        doctorSplitDraft.mode,
        doctorSplitInput,
      );
      if (!parsedSplit) {
        setError("Enter a valid doctor compensation value.");
        return;
      }
      doctorValues = parsedSplit;
    }
    const doctorLabel =
      engagements.find((e) => e.engagementId === selectedDoctor)?.displayName ??
      selectedDoctor;
    const job: SaveIntent = {
      key: crypto.randomUUID(),
      summary: doctorOverrideEnabled
        ? "Doctor’s share for " + doctorLabel
        : "Reset doctor compensation for " + doctorLabel,
      body: {
        expectedVersion: settings.version,
        scope: "DOCTOR",
        engagementId: selectedDoctor,
        values: doctorValues,
      },
    };
    intentRef.current = job;
    void executeSave(job);
  }

  function handleRetrySameKey() {
    if (!intentRef.current || phase === "saving") return;
    void executeSave(intentRef.current);
  }

  async function handleRecoverRefresh() {
    if (await loadSettings()) {
      intentRef.current = null;
      setPhase("idle");
    }
  }

  const busy = phase === "saving" || loading;

  return (
    <section className="fa-root" aria-labelledby={headingId} aria-busy={busy}>
      <div className="fa-header">
        <div>
          <p className="fa-eyebrow">Owner finance configuration</p>
          <h2 id={headingId}>Payment policy &amp; compensation</h2>
          <p className="fa-subtitle">
            Branch: <strong>{branch}</strong>
            {settings ? ` · Settings version ${settings.version}` : ""}
          </p>
        </div>
        <button
          type="button"
          className="fa-btn fa-btn-soft"
          onClick={() => void loadSettings()}
          disabled={phase === "saving"}
        >
          <RefreshCw size={16} aria-hidden="true" />
          Refresh
        </button>
      </div>

      <div
        className="fa-live"
        role="status"
        aria-live="polite"
        aria-atomic="true"
      >
        {notice && (
          <div className="fa-banner fa-banner-ok">
            <CheckCircle2 size={18} aria-hidden="true" />
            <span>{notice}</span>
          </div>
        )}
      </div>

      {error && (
        <div className="fa-banner fa-banner-warn" role="alert">
          <AlertTriangle size={18} aria-hidden="true" />
          <div className="fa-banner-body">
            <p>{error}</p>
            {phase === "unknown" && (
              <div className="fa-banner-actions">
                <button
                  type="button"
                  className="fa-btn fa-btn-solid"
                  onClick={handleRetrySameKey}
                >
                  Retry same save
                </button>
                <button
                  type="button"
                  className="fa-btn fa-btn-soft"
                  onClick={() => void handleRecoverRefresh()}
                >
                  Refresh settings
                </button>
              </div>
            )}
            {phase === "escalate" && (
              <div className="fa-banner-actions">
                <button
                  type="button"
                  className="fa-btn fa-btn-soft"
                  onClick={() => void handleRecoverRefresh()}
                >
                  Refresh settings
                </button>
              </div>
            )}
          </div>
        </div>
      )}

      <div className="fa-tabs" role="tablist" aria-label="Settings scope">
        <button
          type="button"
          role="tab"
          aria-selected={scope === "CLINIC"}
          className="fa-tab"
          onClick={() => setScope("CLINIC")}
          disabled={phase !== "idle"}
        >
          Clinic defaults
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={scope === "BRANCH"}
          className="fa-tab"
          onClick={() => setScope("BRANCH")}
          disabled={phase !== "idle"}
        >
          Branch settings
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={scope === "DOCTOR"}
          className="fa-tab"
          onClick={() => setScope("DOCTOR")}
          disabled={phase !== "idle"}
        >
          Doctor’s share
        </button>
      </div>

      {loading && !settings ? (
        <div className="fa-panel">Loading payment policy...</div>
      ) : settings ? (
        <div className="fa-grid">
          <div className="fa-panel fa-editor">
            {scope === "CLINIC" && (
              <>
                <div className="fa-section-head">
                  <div>
                    <h3>Clinic defaults</h3>
                    <p className="fa-hint">
                      Applies across all active branches unless overridden.
                      Requires active owner grants across all active branches.
                    </p>
                  </div>
                  <button
                    type="button"
                    className="fa-btn fa-btn-soft"
                    onClick={() => {
                      setClinicDraft(DEFAULT_POLICY);
                      setClinicSplitInput("0");
                    }}
                    disabled={phase !== "idle"}
                  >
                    <RotateCcw size={15} aria-hidden="true" />
                    Recommended defaults
                  </button>
                </div>

                <PolicyFields
                  policy={clinicDraft}
                  splitInput={clinicSplitInput}
                  onSplitInputChange={(val) => {
                    setClinicSplitInput(val);
                    const parsed = inputValueToSplit(
                      clinicDraft.split.mode,
                      val,
                    );
                    if (parsed) {
                      setClinicDraft((p) => ({ ...p, split: parsed }));
                    }
                  }}
                  onChange={(patch) =>
                    setClinicDraft((prev) => ({ ...prev, ...patch }))
                  }
                  onToggleMethod={(m) =>
                    setClinicDraft((prev) => ({
                      ...prev,
                      methods: toggleMethod(prev.methods, m),
                    }))
                  }
                  disabled={phase !== "idle"}
                />
              </>
            )}

            {scope === "BRANCH" && (
              <>
                <div className="fa-section-head">
                  <div>
                    <h3>Branch settings · {branch}</h3>
                    <p className="fa-hint">
                      This branch uses the clinic settings unless you change
                      them here. Zero is a valid amount. Reset to use the clinic
                      setting again.
                    </p>
                  </div>
                  <button
                    type="button"
                    className="fa-btn fa-btn-soft"
                    onClick={() => {
                      setBranchDraft({});
                      setBranchSplitInput(
                        splitToInputValue(settings.clinic.split),
                      );
                    }}
                    disabled={
                      phase !== "idle" || Object.keys(branchDraft).length === 0
                    }
                  >
                    <RotateCcw size={15} aria-hidden="true" />
                    Reset all overrides
                  </button>
                </div>

                <BranchOverrideList
                  clinic={settings.clinic}
                  branch={branchDraft}
                  branchSplitInput={branchSplitInput}
                  onToggleOverride={setBranchFieldOverride}
                  onChangeField={(field, value) =>
                    setBranchDraft((prev) => ({ ...prev, [field]: value }))
                  }
                  onSplitInputChange={(val) => {
                    setBranchSplitInput(val);
                    const mode =
                      branchDraft.split?.mode ?? settings.clinic.split.mode;
                    const parsed = inputValueToSplit(mode, val);
                    if (parsed) {
                      setBranchDraft((prev) => ({ ...prev, split: parsed }));
                    }
                  }}
                  onToggleMethod={(m) => {
                    const current =
                      branchDraft.methods ?? settings.clinic.methods;
                    setBranchDraft((prev) => ({
                      ...prev,
                      methods: toggleMethod(current, m),
                    }));
                  }}
                  disabled={phase !== "idle"}
                />
              </>
            )}

            {scope === "DOCTOR" && (
              <>
                <div className="fa-section-head">
                  <div>
                    <h3>Doctor’s share</h3>
                    <p className="fa-hint">
                      Choose a doctor to set their share of each consultation
                      fee. Other settings stay the same.
                    </p>
                  </div>
                </div>

                <div className="fa-field">
                  <label htmlFor={doctorSelectId}>Choose doctor</label>
                  <select
                    id={doctorSelectId}
                    value={selectedDoctor}
                    onChange={(e) => handleDoctorChange(e.target.value)}
                    disabled={phase !== "idle" || engagements.length === 0}
                  >
                    {engagements.length === 0 && (
                      <option value="">No doctors assigned</option>
                    )}
                    {engagements.map((eng) => (
                      <option key={eng.engagementId} value={eng.engagementId}>
                        {eng.displayName}
                        {eng.feePaise != null
                          ? ` (${formatInr(eng.feePaise)})`
                          : ""}
                        {eng.status !== "ACTIVE" ? ` · ${eng.status}` : ""}
                        {settings.doctors[eng.engagementId]
                          ? " · Custom split"
                          : ""}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="fa-inherit-box">
                  <span>
                    Branch default:{" "}
                    <strong>
                      {formatSplit(
                        settings.branch.split ?? settings.clinic.split,
                      )}
                    </strong>
                  </span>
                  <div className="fa-inline-actions">
                    <label className="fa-check">
                      <input
                        type="checkbox"
                        checked={doctorOverrideEnabled}
                        onChange={(e) => {
                          const checked = e.target.checked;
                          setDoctorOverrideEnabled(checked);
                          if (!checked) {
                            const inherited =
                              settings.branch.split ?? settings.clinic.split;
                            setDoctorSplitDraft(inherited);
                            setDoctorSplitInput(splitToInputValue(inherited));
                          }
                        }}
                        disabled={phase !== "idle" || !selectedDoctor}
                      />
                      <span>Set a different share for this doctor</span>
                    </label>
                    {doctorOverrideEnabled && (
                      <button
                        type="button"
                        className="fa-btn fa-btn-ghost"
                        onClick={() => {
                          setDoctorOverrideEnabled(false);
                          const inherited =
                            settings.branch.split ?? settings.clinic.split;
                          setDoctorSplitDraft(inherited);
                          setDoctorSplitInput(splitToInputValue(inherited));
                        }}
                        disabled={phase !== "idle"}
                      >
                        <RotateCcw size={14} aria-hidden="true" />
                        Reset
                      </button>
                    )}
                  </div>
                </div>

                {doctorOverrideEnabled && (
                  <SplitFields
                    split={doctorSplitDraft}
                    splitInput={doctorSplitInput}
                    onModeChange={(mode) => {
                      const next: Split = {
                        mode,
                        value: mode === "OFF" ? 0 : doctorSplitDraft.value,
                      };
                      setDoctorSplitDraft(next);
                      setDoctorSplitInput(splitToInputValue(next));
                    }}
                    onInputChange={(val) => {
                      setDoctorSplitInput(val);
                      const parsed = inputValueToSplit(
                        doctorSplitDraft.mode,
                        val,
                      );
                      if (parsed) setDoctorSplitDraft(parsed);
                    }}
                    disabled={phase !== "idle"}
                  />
                )}
              </>
            )}

            <div className="fa-save-bar">
              <button
                type="button"
                className="fa-btn fa-btn-solid"
                onClick={handleSave}
                disabled={phase !== "idle"}
              >
                <Save size={16} aria-hidden="true" />
                {phase === "saving"
                  ? "Saving..."
                  : scope === "DOCTOR" && !doctorOverrideEnabled
                    ? "Use branch default"
                    : "Save settings"}
              </button>
            </div>
          </div>

          <aside className="fa-panel fa-preview" aria-label="Effective preview">
            <h3>Effective preview</h3>
            <dl className="fa-dl">
              <div>
                <dt>Scope</dt>
                <dd>
                  {scope === "CLINIC"
                    ? "All active branches"
                    : scope === "BRANCH"
                      ? branch
                      : (engagements.find(
                          (e) => e.engagementId === selectedDoctor,
                        )?.displayName ?? "Selected doctor")}
                </dd>
              </div>
              <div>
                <dt>Effective</dt>
                <dd>On save for new visits ({todayIst()})</dd>
              </div>
              <div>
                <dt>Recording</dt>
                <dd>{effectivePolicy.enabled ? "Enabled" : "Off"}</dd>
              </div>
              <div>
                <dt>Timing</dt>
                <dd>
                  {TIMING_OPTIONS.find(
                    (t) => t.value === effectivePolicy.timing,
                  )?.label ?? effectivePolicy.timing}
                </dd>
              </div>
              <div>
                <dt>Methods</dt>
                <dd>{effectivePolicy.methods.join(", ")}</dd>
              </div>
              <div>
                <dt>Refunds</dt>
                <dd>
                  {effectivePolicy.ownerOnly
                    ? "Owner-only initiation"
                    : "Reception requests, owner approves"}
                  {effectivePolicy.dual ? " · Dual review" : ""}
                  {effectivePolicy.evidence ? " · Evidence required" : ""}
                  {effectivePolicy.allowAlternate
                    ? " · Alternate method allowed"
                    : " · Original method"}
                </dd>
              </div>
              <div>
                <dt>Compensation</dt>
                <dd>{formatSplit(effectivePolicy.split)}</dd>
              </div>
            </dl>

            <div className="fa-worked">
              <h4>Worked fee example</h4>
              <div className="fa-field">
                <label htmlFor={sampleFeeId}>Sample fee (INR)</label>
                <input
                  id={sampleFeeId}
                  type="number"
                  min="0"
                  step="1"
                  value={sampleFeeInput}
                  onChange={(e) => setSampleFeeInput(e.target.value)}
                />
              </div>
              {worked.warning ? (
                <p className="fa-warn-text">{worked.warning}</p>
              ) : (
                <dl className="fa-dl fa-dl-compact">
                  <div>
                    <dt>Quoted fee</dt>
                    <dd className="fa-num">{formatInr(sampleFeePaise)}</dd>
                  </div>
                  <div>
                    <dt>Doctor share</dt>
                    <dd className="fa-num">{formatInr(worked.doctorPaise)}</dd>
                  </div>
                  <div>
                    <dt>Clinic share</dt>
                    <dd className="fa-num">{formatInr(worked.clinicPaise)}</dd>
                  </div>
                  {worked.unallocatedPaise > 0 && (
                    <div>
                      <dt>No split</dt>
                      <dd className="fa-num">
                        {formatInr(worked.unallocatedPaise)}
                      </dd>
                    </div>
                  )}
                </dl>
              )}
            </div>
          </aside>
        </div>
      ) : null}
    </section>
  );
}

function PolicyFields({
  policy,
  splitInput,
  onSplitInputChange,
  onChange,
  onToggleMethod,
  disabled,
}: {
  policy: Policy;
  splitInput: string;
  onSplitInputChange: (val: string) => void;
  onChange: (patch: Partial<Policy>) => void;
  onToggleMethod: (method: Method) => void;
  disabled: boolean;
}) {
  const timingId = useId();
  return (
    <div className="fa-fields">
      <label className="fa-check">
        <input
          type="checkbox"
          checked={policy.enabled}
          onChange={(e) => onChange({ enabled: e.target.checked })}
          disabled={disabled}
        />
        <span>Enable payment recording for new visits</span>
      </label>

      <div className="fa-field">
        <label htmlFor={timingId}>Collection prompt timing</label>
        <select
          id={timingId}
          value={policy.timing}
          onChange={(e) => onChange({ timing: e.target.value as Timing })}
          disabled={disabled}
        >
          {TIMING_OPTIONS.map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </select>
        <small className="fa-hint">
          {TIMING_OPTIONS.find((o) => o.value === policy.timing)?.hint}
        </small>
      </div>

      <fieldset className="fa-fieldset">
        <legend>Accepted methods (at least one required)</legend>
        <div className="fa-check-row">
          {METHOD_OPTIONS.map((m) => (
            <label key={m.value} className="fa-check">
              <input
                type="checkbox"
                checked={policy.methods.includes(m.value)}
                onChange={() => onToggleMethod(m.value)}
                disabled={
                  disabled ||
                  (policy.methods.includes(m.value) &&
                    policy.methods.length <= 1)
                }
              />
              <span>{m.label}</span>
            </label>
          ))}
        </div>
      </fieldset>

      <fieldset className="fa-fieldset">
        <legend>Refund &amp; approval controls</legend>
        <label className="fa-check">
          <input
            type="checkbox"
            checked={policy.ownerOnly}
            onChange={(e) => onChange({ ownerOnly: e.target.checked })}
            disabled={disabled}
          />
          <span>Owner-only refund initiation</span>
        </label>
        <label className="fa-check">
          <input
            type="checkbox"
            checked={policy.allowAlternate}
            onChange={(e) => onChange({ allowAlternate: e.target.checked })}
            disabled={disabled}
          />
          <span>Let an owner refund by a different payment method</span>
        </label>
        <label className="fa-check">
          <input
            type="checkbox"
            checked={policy.dual}
            onChange={(e) => onChange({ dual: e.target.checked })}
            disabled={disabled}
          />
          <span>The person requesting a refund cannot approve it</span>
        </label>
        <label className="fa-check">
          <input
            type="checkbox"
            checked={policy.evidence}
            onChange={(e) => onChange({ evidence: e.target.checked })}
            disabled={disabled}
          />
          <span>
            Require a reference such as REF-1234 for every refund request
          </span>
        </label>
      </fieldset>

      <SplitFields
        split={policy.split}
        splitInput={splitInput}
        onModeChange={(mode) => {
          const next: Split = {
            mode,
            value: mode === "OFF" ? 0 : policy.split.value,
          };
          onSplitInputChange(splitToInputValue(next));
          onChange({ split: next });
        }}
        onInputChange={onSplitInputChange}
        disabled={disabled}
      />
    </div>
  );
}

function SplitFields({
  split,
  splitInput,
  onModeChange,
  onInputChange,
  disabled,
}: {
  split: Split;
  splitInput: string;
  onModeChange: (mode: SplitMode) => void;
  onInputChange: (val: string) => void;
  disabled: boolean;
}) {
  const modeId = useId();
  const valId = useId();
  return (
    <fieldset className="fa-fieldset">
      <legend>How to divide the consultation fee</legend>
      <div className="fa-split-row">
        <div className="fa-field">
          <label htmlFor={modeId}>Split mode</label>
          <select
            id={modeId}
            value={split.mode}
            onChange={(e) => onModeChange(e.target.value as SplitMode)}
            disabled={disabled}
          >
            {SPLIT_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>
        {split.mode !== "OFF" && (
          <div className="fa-field">
            <label htmlFor={valId}>
              {split.mode === "PERCENT"
                ? "Doctor share (%)"
                : split.mode === "DOCTOR_FIXED"
                  ? "Doctor’s share (₹)"
                  : "Clinic’s share (₹)"}
            </label>
            <input
              id={valId}
              type="number"
              min="0"
              max={split.mode === "PERCENT" ? "100" : undefined}
              step="0.01"
              value={splitInput}
              onChange={(e) => onInputChange(e.target.value)}
              disabled={disabled}
            />
          </div>
        )}
      </div>
    </fieldset>
  );
}

function BranchOverrideList({
  clinic,
  branch,
  branchSplitInput,
  onToggleOverride,
  onChangeField,
  onSplitInputChange,
  onToggleMethod,
  disabled,
}: {
  clinic: Policy;
  branch: Partial<Policy>;
  branchSplitInput: string;
  onToggleOverride: <K extends keyof Policy>(
    field: K,
    override: boolean,
  ) => void;
  onChangeField: <K extends keyof Policy>(field: K, value: Policy[K]) => void;
  onSplitInputChange: (val: string) => void;
  onToggleMethod: (method: Method) => void;
  disabled: boolean;
}) {
  const timingId = useId();
  const isOverridden = (k: keyof Policy) => branch[k] !== undefined;

  return (
    <div className="fa-fields">
      <OverrideCard
        label="Payment recording"
        inherited={clinic.enabled ? "Enabled" : "Off"}
        overridden={isOverridden("enabled")}
        onToggle={(next) => onToggleOverride("enabled", next)}
        disabled={disabled}
      >
        <label className="fa-check">
          <input
            type="checkbox"
            checked={branch.enabled ?? clinic.enabled}
            onChange={(e) => onChangeField("enabled", e.target.checked)}
            disabled={disabled}
          />
          <span>Enable payment recording for new visits</span>
        </label>
      </OverrideCard>

      <OverrideCard
        label="Prompt timing"
        inherited={
          TIMING_OPTIONS.find((t) => t.value === clinic.timing)?.label ??
          clinic.timing
        }
        overridden={isOverridden("timing")}
        onToggle={(next) => onToggleOverride("timing", next)}
        disabled={disabled}
      >
        <div className="fa-field">
          <label htmlFor={timingId}>Branch timing</label>
          <select
            id={timingId}
            value={branch.timing ?? clinic.timing}
            onChange={(e) => onChangeField("timing", e.target.value as Timing)}
            disabled={disabled}
          >
            {TIMING_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>
      </OverrideCard>

      <OverrideCard
        label="Accepted methods"
        inherited={clinic.methods.join(", ")}
        overridden={isOverridden("methods")}
        onToggle={(next) => onToggleOverride("methods", next)}
        disabled={disabled}
      >
        <div className="fa-check-row">
          {METHOD_OPTIONS.map((m) => {
            const active = branch.methods ?? clinic.methods;
            return (
              <label key={m.value} className="fa-check">
                <input
                  type="checkbox"
                  checked={active.includes(m.value)}
                  onChange={() => onToggleMethod(m.value)}
                  disabled={
                    disabled || (active.includes(m.value) && active.length <= 1)
                  }
                />
                <span>{m.label}</span>
              </label>
            );
          })}
        </div>
      </OverrideCard>

      <OverrideCard
        label="Owner-only refund initiation"
        inherited={clinic.ownerOnly ? "Yes" : "No"}
        overridden={isOverridden("ownerOnly")}
        onToggle={(next) => onToggleOverride("ownerOnly", next)}
        disabled={disabled}
      >
        <label className="fa-check">
          <input
            type="checkbox"
            checked={branch.ownerOnly ?? clinic.ownerOnly}
            onChange={(e) => onChangeField("ownerOnly", e.target.checked)}
            disabled={disabled}
          />
          <span>Owner-only refund initiation</span>
        </label>
      </OverrideCard>

      <OverrideCard
        label="Alternate return method"
        inherited={clinic.allowAlternate ? "Allowed" : "Original only"}
        overridden={isOverridden("allowAlternate")}
        onToggle={(next) => onToggleOverride("allowAlternate", next)}
        disabled={disabled}
      >
        <label className="fa-check">
          <input
            type="checkbox"
            checked={branch.allowAlternate ?? clinic.allowAlternate}
            onChange={(e) => onChangeField("allowAlternate", e.target.checked)}
            disabled={disabled}
          />
          <span>Let an owner refund by a different payment method</span>
        </label>
      </OverrideCard>

      <OverrideCard
        label="Distinct requester & approver"
        inherited={clinic.dual ? "Required" : "Not required"}
        overridden={isOverridden("dual")}
        onToggle={(next) => onToggleOverride("dual", next)}
        disabled={disabled}
      >
        <label className="fa-check">
          <input
            type="checkbox"
            checked={branch.dual ?? clinic.dual}
            onChange={(e) => onChangeField("dual", e.target.checked)}
            disabled={disabled}
          />
          <span>The person requesting a refund cannot approve it</span>
        </label>
      </OverrideCard>

      <OverrideCard
        label="Refund request evidence"
        inherited={clinic.evidence ? "Required" : "Optional"}
        overridden={isOverridden("evidence")}
        onToggle={(next) => onToggleOverride("evidence", next)}
        disabled={disabled}
      >
        <label className="fa-check">
          <input
            type="checkbox"
            checked={branch.evidence ?? clinic.evidence}
            onChange={(e) => onChangeField("evidence", e.target.checked)}
            disabled={disabled}
          />
          <span>
            Require a reference such as REF-1234 for every refund request
          </span>
        </label>
      </OverrideCard>

      <OverrideCard
        label="How to divide the consultation fee"
        inherited={formatSplit(clinic.split)}
        overridden={isOverridden("split")}
        onToggle={(next) => onToggleOverride("split", next)}
        disabled={disabled}
      >
        <SplitFields
          split={branch.split ?? clinic.split}
          splitInput={branchSplitInput}
          onModeChange={(mode) => {
            const current = branch.split ?? clinic.split;
            const next: Split = {
              mode,
              value: mode === "OFF" ? 0 : current.value,
            };
            onSplitInputChange(splitToInputValue(next));
            onChangeField("split", next);
          }}
          onInputChange={onSplitInputChange}
          disabled={disabled}
        />
      </OverrideCard>
    </div>
  );
}

function OverrideCard({
  label,
  inherited,
  overridden,
  onToggle,
  disabled,
  children,
}: {
  label: string;
  inherited: string;
  overridden: boolean;
  onToggle: (override: boolean) => void;
  disabled: boolean;
  children: React.ReactNode;
}) {
  return (
    <div className={`fa-override ${overridden ? "is-overridden" : ""}`}>
      <div className="fa-override-head">
        <div>
          <strong>{label}</strong>
          <small className="fa-hint">
            {overridden
              ? `Custom for this branch · Clinic setting: ${inherited}`
              : `Using clinic setting: ${inherited}`}
          </small>
        </div>
        <button
          type="button"
          className="fa-btn fa-btn-ghost"
          onClick={() => onToggle(!overridden)}
          disabled={disabled}
        >
          {overridden ? (
            <>
              <RotateCcw size={14} aria-hidden="true" />
              Reset
            </>
          ) : (
            "Change for this branch"
          )}
        </button>
      </div>
      {overridden && <div className="fa-override-body">{children}</div>}
    </div>
  );
}

function FinanceReportView({
  branch,
  base,
  requestApi,
}: {
  branch: string;
  base: string;
  requestApi: RequestApiFn;
}) {
  const headingId = useId();
  const dayInputId = useId();
  const [day, setDay] = useState(() => todayIst());
  const [report, setReport] = useState<ReportResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const abortRef = useRef<AbortController | null>(null);

  const loadReport = useCallback(
    async (targetDay: string) => {
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;
      setReport(null);
      setLoading(true);
      setError("");
      try {
        const res = await requestApi<ReportResponse>(
          "payments/report?day=" + encodeURIComponent(targetDay),
          { signal: controller.signal },
        );
        if (controller.signal.aborted) return;
        setReport(res);
      } catch (e) {
        if (controller.signal.aborted) return;
        if (e instanceof ApiError) {
          setError(
            ERROR_MESSAGES[e.code] ??
              "Could not load finance report for this day.",
          );
        } else {
          setError("Could not load finance report. Check your connection.");
        }
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    },
    [requestApi],
  );

  useEffect(() => {
    const timer = setTimeout(() => void loadReport(day), 0);
    return () => {
      clearTimeout(timer);
      abortRef.current?.abort();
    };
  }, [base, day, loadReport]);

  return (
    <section
      className="fa-root"
      aria-labelledby={headingId}
      aria-busy={loading}
    >
      <div className="fa-header">
        <div>
          <p className="fa-eyebrow">Owner finance reporting</p>
          <h2 id={headingId}>Daily collections &amp; doctor shares</h2>
          <p className="fa-subtitle">
            Branch: <strong>{branch}</strong> · This report does not send money.
          </p>
        </div>
        <div className="fa-day-controls">
          <button
            type="button"
            className="fa-btn fa-btn-soft"
            aria-label="Previous day"
            onClick={() => setDay((d) => shiftDay(d, -1))}
            disabled={loading}
          >
            <ChevronLeft size={16} aria-hidden="true" />
          </button>
          <label className="fa-sr-only" htmlFor={dayInputId}>
            Report date
          </label>
          <input
            id={dayInputId}
            type="date"
            className="fa-date-input"
            value={day}
            onChange={(e) => {
              if (e.target.value) setDay(e.target.value);
            }}
            disabled={loading}
          />
          <button
            type="button"
            className="fa-btn fa-btn-soft"
            aria-label="Next day"
            onClick={() => setDay((d) => shiftDay(d, 1))}
            disabled={loading}
          >
            <ChevronRight size={16} aria-hidden="true" />
          </button>
          <button
            type="button"
            className="fa-btn fa-btn-soft"
            onClick={() => void loadReport(day)}
            disabled={loading}
          >
            <RefreshCw size={16} aria-hidden="true" />
            Refresh
          </button>
        </div>
      </div>

      {error && (
        <div className="fa-banner fa-banner-warn" role="alert">
          <AlertTriangle size={18} aria-hidden="true" />
          <p>{error}</p>
        </div>
      )}

      {loading && !report ? (
        <div className="fa-panel">Loading daily finance report...</div>
      ) : report ? (
        <>
          <div className="fa-kpis" aria-label="Branch totals">
            <KpiCard
              label="Net collected"
              value={formatInr(report.total.netPaise)}
              detail={`Collected ${formatInr(report.total.collectedPaise)} · Refunded ${formatInr(report.total.reversedPaise)}`}
            />
            <KpiCard
              label="Booked & outstanding"
              value={formatInr(report.total.bookedPaise)}
              detail={`Outstanding ${formatInr(report.total.outstandingPaise)} · ${report.total.completed}/${report.total.visits} completed`}
            />
            <KpiCard
              label="Doctor / Clinic split"
              value={`${formatInr(report.total.doctorPaise)} / ${formatInr(report.total.clinicPaise)}`}
              detail={`No split ${formatInr(report.total.unallocatedPaise)} · Change in pending payments ${formatInr(report.total.unearnedPaise)}`}
            />
            <KpiCard
              label="Needs review"
              value={String(report.total.reviewCount)}
              detail="Refunds to check, including visits that stayed open after a refund"
              highlight={report.total.reviewCount > 0}
            />
          </div>

          <details className="fa-panel">
            <summary>How to read these amounts</summary>
            <p>No split means the clinic has not set a doctor’s share for these payments.</p>
            <p>
              A payment stays pending until the visit is complete. For example,
              if a patient pays ₹500 on Monday and sees the doctor on Tuesday,
              pending payments go up by ₹500 on Monday and down by ₹500 on
              Tuesday. That decrease does not mean the patient got a refund.
            </p>
          </details>

          <div className="fa-panel">
            <div className="fa-section-head">
              <div>
                <h3>By doctor · {report.day}</h3>
                <p className="fa-hint">
                  Visits count on the appointment date. Payments and refunds
                  count on the day you record them. The doctor’s share counts
                  once the visit is complete and paid.
                </p>
              </div>
            </div>

            {report.rows.length === 0 ? (
              <p className="fa-empty">
                No practitioner activity for {report.day}.
              </p>
            ) : (
              <div className="fa-table-wrap">
                <table className="fa-table">
                  <thead>
                    <tr>
                      <th scope="col">Practitioner</th>
                      <th scope="col" className="fa-num">
                        Visits
                      </th>
                      <th scope="col" className="fa-num">
                        Booked
                      </th>
                      <th scope="col" className="fa-num">
                        Outstanding
                      </th>
                      <th scope="col" className="fa-num">
                        Collected
                      </th>
                      <th scope="col" className="fa-num">
                        Refunded
                      </th>
                      <th scope="col" className="fa-num">
                        Net
                      </th>
                      <th scope="col" className="fa-num">
                        Doctor
                      </th>
                      <th scope="col" className="fa-num">
                        Clinic
                      </th>
                      <th scope="col" className="fa-num">
                        No split
                      </th>
                      <th scope="col" className="fa-num">
                        Change in pending payments
                      </th>
                      <th scope="col" className="fa-num">
                        Review
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {report.rows.map((row) => (
                      <tr key={row.practitioner}>
                        <th scope="row">{row.practitioner}</th>
                        <td className="fa-num">
                          {row.completed}/{row.visits}
                        </td>
                        <td className="fa-num">{formatInr(row.bookedPaise)}</td>
                        <td className="fa-num">
                          {formatInr(row.outstandingPaise)}
                        </td>
                        <td className="fa-num">
                          {formatInr(row.collectedPaise)}
                        </td>
                        <td className="fa-num">
                          {formatInr(row.reversedPaise)}
                        </td>
                        <td className="fa-num">{formatInr(row.netPaise)}</td>
                        <td className="fa-num">{formatInr(row.doctorPaise)}</td>
                        <td className="fa-num">{formatInr(row.clinicPaise)}</td>
                        <td className="fa-num">
                          {formatInr(row.unallocatedPaise)}
                        </td>
                        <td className="fa-num">
                          {formatInr(row.unearnedPaise)}
                        </td>
                        <td className="fa-num">{row.reviewCount}</td>
                      </tr>
                    ))}
                  </tbody>
                  <tfoot>
                    <tr>
                      <th scope="row">
                        {report.total.practitioner || "Total"}
                      </th>
                      <td className="fa-num">
                        {report.total.completed}/{report.total.visits}
                      </td>
                      <td className="fa-num">
                        {formatInr(report.total.bookedPaise)}
                      </td>
                      <td className="fa-num">
                        {formatInr(report.total.outstandingPaise)}
                      </td>
                      <td className="fa-num">
                        {formatInr(report.total.collectedPaise)}
                      </td>
                      <td className="fa-num">
                        {formatInr(report.total.reversedPaise)}
                      </td>
                      <td className="fa-num">
                        {formatInr(report.total.netPaise)}
                      </td>
                      <td className="fa-num">
                        {formatInr(report.total.doctorPaise)}
                      </td>
                      <td className="fa-num">
                        {formatInr(report.total.clinicPaise)}
                      </td>
                      <td className="fa-num">
                        {formatInr(report.total.unallocatedPaise)}
                      </td>
                      <td className="fa-num">
                        {formatInr(report.total.unearnedPaise)}
                      </td>
                      <td className="fa-num">{report.total.reviewCount}</td>
                    </tr>
                  </tfoot>
                </table>
              </div>
            )}
          </div>

          <div className="fa-panel">
            <div className="fa-section-head">
              <div>
                <h3>Payments and refunds · {report.day}</h3>
                <p className="fa-hint">
                  Payments and refunds recorded on this date.
                </p>
              </div>
            </div>

            {report.entries.length === 0 ? (
              <p className="fa-empty">No entries posted on {report.day}.</p>
            ) : (
              <div className="fa-table-wrap">
                <table className="fa-table">
                  <thead>
                    <tr>
                      <th scope="col">Time</th>
                      <th scope="col">Action</th>
                      <th scope="col">Method</th>
                      <th scope="col" className="fa-num">
                        Amount
                      </th>
                      <th scope="col">Practitioner</th>
                      <th scope="col">Actor</th>
                      <th scope="col">Receipt ID</th>
                    </tr>
                  </thead>
                  <tbody>
                    {report.entries.map((entry) => (
                      <tr key={entry.id}>
                        <td>{formatIstTime(entry.postedAt)}</td>
                        <td>{entry.action}</td>
                        <td>{entry.method}</td>
                        <td className="fa-num">
                          {formatInr(entry.amountPaise)}
                        </td>
                        <td>{entry.practitioner}</td>
                        <td>{entry.collector}</td>
                        <td className="fa-mono">{entry.id}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      ) : null}
    </section>
  );
}

function KpiCard({
  label,
  value,
  detail,
  highlight = false,
}: {
  label: string;
  value: string;
  detail: string;
  highlight?: boolean;
}) {
  return (
    <div className={`fa-kpi ${highlight ? "is-highlight" : ""}`}>
      <span className="fa-kpi-label">{label}</span>
      <strong className="fa-kpi-value fa-num">{value}</strong>
      <small className="fa-hint">{detail}</small>
    </div>
  );
}
