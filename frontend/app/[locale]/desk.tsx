"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  ArrowRight,
  Building2,
  Check,
  Cross,
  LockKeyhole,
  LogOut,
  Fingerprint,
  UserPlus,
} from "lucide-react";
import Workspace, { Accept, AccountCenter } from "./workspace";
import messages from "../../messages/en.json";
import type {
  ContextResponse,
  BranchProjection,
} from "../../lib/api/generated/types";
import { ScopeController } from "../../lib/api/scope";

const t = messages.shell;

type Status = "loading" | "guest" | "error" | "ready" | "locked";

const pendingLogout = "clinic-signout-pending";

export default function Desk({
  methods = false,
  platform = false,
}: {
  methods?: boolean;
  platform?: boolean;
}) {
  const [lockFailed, setLockFailed] = useState(false);
  const attempted = useRef("");
  const [hasInvite, showInvite] = useState(false);
  const [token, setToken] = useState("");
  const [status, setStatus] = useState<Status>("loading");
  const [ctx, setContext] = useState<ContextResponse | null>(null);
  const guard = useRef(new ScopeController<ContextResponse>());
  const channel = useRef<BroadcastChannel | null>(null);
  const busy = useRef(false);
  const clear = useCallback((next: Status) => {
    guard.current.clearAll();
    setToken("");
    setContext(null);
    setStatus(next);
  }, []);
  const request = useCallback(
    async (
      path = "context",
      current?: ContextResponse,
      target?: BranchProjection,
    ) => {
      if (current) {
        busy.current = true;
        clear("loading");
      } else if (busy.current) return;
      const scope = guard.current;
      const { signal, capturedVersion } = scope.beginRequest();
      try {
        if (path === "auth/logout") {
          channel.current?.postMessage("lock");
          try {
            localStorage.setItem(pendingLogout, "1");
          } catch {
            /* Still send logout if storage is disabled. */
          }
        }
        const res = await fetch("/api/v1/" + path, {
          method: current ? "POST" : "GET",
          signal,
          cache: "no-store",
          headers: current
            ? {
                "X-CSRF-Token": current.csrfToken,
                "Content-Type": "application/json",
              }
            : {},
          body: target
            ? JSON.stringify({ orgId: target.orgId, branchId: target.branchId })
            : undefined,
        });
        if (signal.aborted) return;
        if (res.status === 401 || (res.ok && path === "auth/logout")) {
          try {
            localStorage.removeItem(pendingLogout);
          } catch {
            /* No active session. */
          }
          if (current) showInvite(false);
          attempted.current = "";
          clear("guest");
          if (current) channel.current?.postMessage("reload");
          return;
        }
        if (!res.ok) throw Error();
        const data: ContextResponse = await res.json();
        if (
          signal.aborted ||
          !scope.applyResponse(capturedVersion, "context", data)
        )
          return;
        if (localStorage.getItem(pendingLogout)) {
          clear("locked");
          setLockFailed(true);
          try {
            const retry = await fetch("/api/v1/auth/logout", {
              method: "POST",
              headers: { "X-CSRF-Token": data.csrfToken },
              keepalive: true,
            });
            if (retry.ok || retry.status === 401) {
              localStorage.removeItem(pendingLogout);
              setLockFailed(false);
            }
          } catch {
            /* Keep the warning visible and retry on reload. */
          }
          return;
        }
        scope.switchScope(
          data.activeOrgId,
          data.activeBranchId,
          data.scopeVersion,
        );
        setContext(data);
        setStatus("ready");
        if (current) channel.current?.postMessage("reload");
      } catch {
        if (!signal.aborted) clear("error");
      } finally {
        if (current) busy.current = false;
      }
    },
    [clear],
  );
  useEffect(() => {
    const bus = new BroadcastChannel("clinic-session");
    channel.current = bus;
    const refresh = () => {
      if (!busy.current) {
        clear("loading");
        void request();
      }
    };
    bus.onmessage = (event) =>
      event.data === "lock" ? clear("locked") : refresh();
    const resume = (event: PageTransitionEvent) => {
      if (event.persisted) refresh();
    };
    window.addEventListener("pageshow", resume);
    const fragment = new URLSearchParams(window.location.hash.slice(1)).get(
      "token",
    );
    if (fragment)
      window.history.replaceState(null, "", window.location.pathname);
    if (fragment)
      queueMicrotask(() => {
        setToken(fragment);
        showInvite(true);
      });
    const pending = setTimeout(() => {
      void request();
    }, 0);
    const controller = guard.current;
    return () => {
      clearTimeout(pending);
      bus.close();
      controller.clearAll();
      window.removeEventListener("pageshow", resume);
    };
  }, [clear, request]);
  const latest = useRef<ContextResponse | null>(null);
  useEffect(() => {
    latest.current = ctx;
  }, [ctx]);
  const lock = useCallback(() => {
    const ctx = latest.current;
    if (!ctx) return;
    attempted.current = "";
    showInvite(false);
    setLockFailed(false);
    try {
      localStorage.setItem(pendingLogout, "1");
    } catch {
      /* Still revoke on the server. */
    }
    void fetch("/api/v1/auth/logout", {
      method: "POST",
      headers: { "X-CSRF-Token": ctx.csrfToken },
      keepalive: true,
    })
      .then((r) => {
        if (r.ok || r.status === 401) localStorage.removeItem(pendingLogout);
        else setLockFailed(true);
      })
      .catch(() => setLockFailed(true));
    clear("locked");
    channel.current?.postMessage("lock");
  }, [clear]);
  useEffect(() => {
    if (status !== "ready") return;
    let timer: ReturnType<typeof setTimeout>;
    const reset = () => {
      clearTimeout(timer);
      timer = setTimeout(lock, 120000);
    };
    let lastSignal = -Infinity;
    const controller = new AbortController();
    const activity = (event: Event) => {
      if (!event.isTrusted || document.visibilityState !== "visible" ||
          (event instanceof KeyboardEvent && event.repeat)) return;
      reset();
      const current = latest.current;
      if (!current || performance.now() - lastSignal < 60000) return;
      lastSignal = performance.now();
      void fetch("/api/v1/context/activity", {
        method: "POST",
        headers: { "X-CSRF-Token": current.csrfToken },
        signal: AbortSignal.any([controller.signal, AbortSignal.timeout(8000)]),
      }).then((response) => {
        if (!controller.signal.aborted && latest.current?.csrfToken === current.csrfToken &&
            (response.status === 401 || response.status === 403)) clear("locked");
      }).catch(() => { /* Never retry activity without another user action. */ });
    };
    reset();
    const interval = setInterval(() => void request(), 30000);
    window.addEventListener("pointerdown", activity);
    window.addEventListener("keydown", activity);
    return () => {
      clearTimeout(timer);
      controller.abort();
      clearInterval(interval);
      window.removeEventListener("pointerdown", activity);
      window.removeEventListener("keydown", activity);
    };
  }, [clear, lock, request, status]);
  const active = ctx?.availableBranches.find(
    (b) => b.branchId === ctx.activeBranchId,
  );
  const locked = status === "locked";
  const wrongPortal = !!ctx && (ctx.realm === "platform") !== platform;
  const single =
    !platform &&
    !wrongPortal &&
    !token &&
    !active &&
    ctx?.availableBranches.length === 1
      ? ctx.availableBranches[0]
      : null;
  useEffect(() => {
    if (!ctx || !single || status !== "ready") return;
    const marker = ctx.accountId + "/" + single.branchId;
    if (attempted.current === marker) return;
    const timer = setTimeout(() => {
      attempted.current = marker;
      void request("context/select", ctx, single);
    }, 0);
    return () => clearTimeout(timer);
  }, [ctx, single, status, request]);
  const refreshAccess = () => {
    channel.current?.postMessage("reload");
    clear("loading");
    void request();
  };
  if (ctx && !wrongPortal && (active || ctx.realm === "platform"))
    return (
      <Workspace
        key={JSON.stringify([
          ctx.accountId,
          ctx.scopeVersion,
          active?.role,
          ctx.activeBranchId,
        ])}
        ctx={ctx}
        active={active}
        token={token}
        lock={lock}
        logout={() => void request("auth/logout", ctx)}
        refresh={refreshAccess}
        switchBranch={(b) => void request("context/select", ctx, b)}
      />
    );
  return (
    <main>
      <article>
        <aside aria-hidden="true">
          <div className="landscape" />
        </aside>
        <section aria-live="polite">
          <div className="logo">
            <span>
              <Cross size={24} strokeWidth={3} />
            </span>
            {t.brand}
          </div>
          {status === "loading" && <p>{t.loading}</p>}
          {(status === "guest" || locked) && (
            <>
              <h1>
                {locked ? t.locked : platform ? "Platform access" : t.title}
              </h1>
              <p>
                {locked
                  ? t.unlock
                  : platform
                    ? "Sign in with your administrator account."
                    : t.intro}
              </p>
              <form
                className="login-options"
                method="get"
                action="/api/v1/auth/login"
              >
                <input
                  type="hidden"
                  name="realm"
                  value={platform ? "platform" : "clinic"}
                />
                {methods && (
                  <button className="primary" name="method" value="passkey">
                    <Fingerprint size={21} />
                    Sign in with passkey
                  </button>
                )}
                <button
                  className={methods ? "other-method" : "primary"}
                  name="method"
                  value={platform || !methods ? "password" : "continue"}
                >
                  {methods ? (
                    <>
                      <LockKeyhole size={18} /> Sign in with password
                    </>
                  ) : (
                    <>
                      {t.login}
                      <ArrowRight size={20} />
                    </>
                  )}
                </button>
                {methods && !platform && !locked && (
                  <button
                    className="new-account"
                    name="method"
                    value="register"
                  >
                    <UserPlus size={17} />
                    Create a clinic or staff account
                  </button>
                )}
                <details>
                  <summary>Need help signing in?</summary>
                  <p>
                    {platform
                      ? "Use your administrator password and personal passkey."
                      : "Choose password for first-time setup. Owners register a passkey. Other staff pair an authenticator app. Use your personal phone on a shared computer."}
                  </p>
                  {methods && !platform && (
                    <button className="add-key" name="method" value="setup">
                      Set up a staff passkey <ArrowRight size={16} />
                    </button>
                  )}
                  <p>
                    Lost access? Ask your clinic owner and platform support to
                    verify your identity independently. Never share a password
                    or sign-in code.
                  </p>
                </details>
                {locked && (
                  <button
                    type="button"
                    className="new-account"
                    onClick={() => setStatus("guest")}
                  >
                    Switch user
                  </button>
                )}
                {lockFailed && (
                  <p role="alert">
                    Sign-out could not be confirmed. Close this browser before
                    leaving the desk.
                  </p>
                )}
              </form>
            </>
          )}
          {status === "guest" && (
            <>
              {hasInvite && (
                <p>Sign in, then reopen your private invitation link.</p>
              )}
            </>
          )}
          {status === "error" && (
            <>
              <h1>{t.error}</h1>
              <p>{t.offline}</p>
              <button className="primary" onClick={() => void request()}>
                {t.retry}
              </button>
            </>
          )}
          {ctx && wrongPortal && (
            <>
              <h1>Another workspace is open</h1>
              <p>Sign out before changing portals.</p>
              <a className="new-account" href={platform ? "/en" : "/en/admin"}>
                Return to your workspace
              </a>
              <button
                className="primary"
                onClick={() => void request("auth/logout", ctx)}
              >
                Sign out
              </button>
            </>
          )}
          {ctx && !wrongPortal && (
            <>
              <h1>
                {ctx.availableBranches.length
                  ? active
                    ? t.active
                    : t.choose
                  : "Set up your workspace"}
              </h1>
              {!ctx.availableBranches.length && (
                <p>
                  Joining a team? Share your account ID privately with the
                  owner. You can also request a new clinic or a doctor profile.
                </p>
              )}
              <div className="branches">
                {[...ctx.availableBranches]
                  .sort(
                    (a, b) =>
                      Number(b.branchId === ctx.recentBranchId) -
                      Number(a.branchId === ctx.recentBranchId),
                  )
                  .map((b) => (
                    <button
                      key={b.branchId}
                      disabled={b === active}
                      onClick={() => void request("context/select", ctx, b)}
                    >
                      <Building2 size={21} />
                      <span>
                        {b.displayName}
                        <small>
                          {t.roles[b.role]}
                          {b.branchId === ctx.recentBranchId
                            ? " · Last used"
                            : ""}
                        </small>
                      </span>
                      {b === active ? <Check /> : <ArrowRight />}
                    </button>
                  ))}
              </div>
              <Accept ctx={ctx} token={token} refresh={refreshAccess} />
              {!ctx.availableBranches.length && (
                <AccountCenter
                  ctx={ctx}
                  refresh={refreshAccess}
                  token={token}
                  compact
                />
              )}
              <footer>
                <button onClick={lock}>
                  <LockKeyhole size={17} />
                  {t.lock}
                </button>
                <button onClick={() => void request("auth/logout", ctx)}>
                  <LogOut size={17} />
                  {t.logout}
                </button>
              </footer>
            </>
          )}
        </section>
      </article>
    </main>
  );
}
