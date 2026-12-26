# MedNearby UI parity inventory

Inspected read-only at `C:\Code\med-nearby\Nearby` revision **`df86a05`** (2026-12-26). No files in MedNearby were modified.

## Reference baseline (`Nearby/package.json`)

- `next`: `16.5.0` (per `design/DESIGN.md`)
- `react`: `19.3.1` (per `design/DESIGN.md`)
- `tailwindcss`: `4.3.3` (per `design/DESIGN.md`)
- `@tanstack/react-query`: `^5.108.6`
- `@tanstack/react-table`: `^8.21.3`
- `lucide-react`: `^1.88.0`
- `class-variance-authority`: `^0.7.1`, `clsx`: `^2.1.1`

## Primitives inventory (`Nearby/components/ui/`)

| Component | Pilot status | Notes and intentional differences |
|---|---|---|
| `button.tsx` | Adopt | Preserve 44px minimum touch target on mobile/desk controls and visible focus ring. |
| `input.tsx`, `label.tsx`, `textarea.tsx` | Adopt | Never persist form inputs in browser storage (`S02`). |
| `dialog.tsx`, `sheet.tsx` | Adopt | Used for desk booking side-panel / mobile full-screen steps and confirmation dialogs. |
| `table.tsx` | Adopt | Render queue & visit rows on **opaque high-contrast surfaces** (no glass over patient rows). |
| `badge.tsx`, `card.tsx`, `separator.tsx`, `skeleton.tsx` | Adopt | Pair status colour with explicit text labels (`design/DESIGN.md`). |
| `select.tsx`, `tabs.tsx`, `radio-group.tsx`, `checkbox.tsx`, `switch.tsx` | Adopt | Used for session selector, slot vs token controls, and branch picker. |
| `tooltip.tsx`, `popover.tsx`, `dropdown-menu.tsx`, `avatar.tsx`, `sonner.tsx` | Adopt (later) | Ensure toast announcements do not steal keyboard focus or expose patient details. |
| `accordion.tsx`, `progress.tsx` | Optional | Not required for M0 shell. |

## Deliberate exclusions

- **No `dexie` / offline persistent cache**: `S02` and `design/DESIGN.md` forbid persisting patient forms or offline write queues in browser storage.
- **No `@zxing/browser`**: barcode scanning belongs to pharmacy inventory, outside clinic pilot scope.
- **No sibling absolute imports**: clinic frontend remains independently buildable.
- **No pharmacy routing, permissions, or data clients**.
