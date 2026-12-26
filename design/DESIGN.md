# Clinic interface baseline

Use Nearby/design/DESIGN.md, app/globals.css, app/[locale]/fonts.ts, lib/theme/presets.ts and components/ui as the reference. Baseline versions in Nearby/package.json are Next.js 16.5.0, React 19.3.1 and Tailwind 4.3.3. Verify compatibility when scaffolding. Use next-intl, TanStack Query and Lucide. Keep locale dictionaries separate from component code.

## Visual parity

Reuse semantic brand, surface, text, focus, spacing and radius tokens. Preserve Lexend and Source Sans 3, locale font fallbacks, restrained teal, aurora backdrop and glass on navigation. Keep tables and patient information on opaque high-contrast surfaces. Honor dark mode, reduced motion and reduced transparency. Keep western digits for times, serials and amounts. English pilot with message keys prepared for MedNearby locales.

At M0 inventory the actual button, input, dialog, table and shell implementations. Record source revisions and intentional differences. Reuse portable primitives through a versioned package or tracked snapshot. Leave pharmacy routing, permissions and data clients behind. Compare screenshots against the same reference theme before release.

## Desk workflow

Desktop header shows branch, local date and account. A session selector shows doctor, hours, delay and remaining capacity. Main area shows the selected queue in service order with serial or slot, patient display name, arrival state, payment and next permitted action. Keep phone details masked until needed. A side panel handles lookup → select or create → choose place → review fee → confirm. Return focus to the selected row after booking. Mobile uses a single-column list and full-screen booking steps.

Show loading, empty, stale, offline, forbidden, full and conflict states. On conflict retain patient selection and refresh available places. Never display optimistic confirmation. Disable writes while offline. If connectivity fails after submission, reconcile with the original key. Give the doctor a focused list without financial controls. No public display of patient names.

## Review checks

Test at 390, 768 and 1440 CSS pixels, light and dark. Require keyboard-only booking, visible focus, labelled controls, text status alongside colour, announced queue changes without focus theft, 4.5:1 normal text contrast and 44px touch targets. Test long names and translated labels. Confirm no horizontal page overflow or clipped critical actions.

## Conflict and privacy states · 0.2

Label draft selection “Not reserved”. Display actual confirmed reference only after commit. Announce availability changes without moving focus. Use separate messages for lost slot, changed fee, changed queue, access loss and unknown status. While checking a submission disable duplicate submit, show a safe status lookup and offer supervisor help after the automatic retry window. On logout or branch change clear sensitive state, including hidden tabs. Hide patient details on inactivity under [S02](../docs/SECURITY.md).

Future checkout shows server-derived remaining time, warns before expiry without announcing every second and offers a fresh selection after expiry. Never imply a countdown guarantees booking. Do not show other patients' names or contacts.