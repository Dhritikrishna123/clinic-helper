import en from "../../messages/en.json";
import type { BranchProjection } from "../../lib/api/generated/types";

interface ShellProps {
  activeBranch?: BranchProjection | null;
  status?: "ready" | "loading" | "empty" | "forbidden" | "locked";
}

/**
 * Localized clinic desk shell displaying only the authorized branch context.
 * No patient data or sensitive identifiers are placed in the tab title or lock screen (S02).
 */
export default function DeskShellPage({ activeBranch = null, status = "empty" }: ShellProps) {
  return (
    <main aria-label={en.shell.brand}>
      <header>
        <h1>{en.shell.brand}</h1>
        <p>
          <span>{en.shell.branchLabel}: </span>
          <strong>{activeBranch ? activeBranch.displayName : "—"}</strong>
        </p>
      </header>

      <section aria-live="polite">
        {status === "loading" && <p>{en.shell.loading}</p>}
        {status === "empty" && <p>{en.shell.empty}</p>}
        {status === "forbidden" && <p role="alert">{en.shell.forbidden}</p>}
        {status === "locked" && (
          <div role="dialog" aria-modal="true" aria-label={en.shell.privacyTitle}>
            <h2>{en.shell.privacyTitle}</h2>
            <p>{en.shell.privacyHint}</p>
          </div>
        )}
        {status === "ready" && activeBranch && (
          <p>
            {activeBranch.displayName} ({activeBranch.role})
          </p>
        )}
      </section>
    </main>
  );
}
