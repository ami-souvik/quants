# @polaris-frame/ui — Design System & Admin UI Guide

`@polaris-frame/ui` is a reusable React design system modeled after the **Shopify Polaris 2026 Dark-Frame** admin aesthetic: a deep `#0a0a0a` outer navigation rail with a subtle emerald ambient glow framing a crisp `#ffffff` inner workspace canvas.

It is intentionally split into **two layers** so the system can grow beyond e-commerce into any SaaS, CMS, CRM, or internal tool:

1. **Design System Core (`@polaris-frame/ui`)** — Domain-agnostic UI primitives (`Button`, `buttonClasses`, `Input`, `Textarea`, `Select`, `Checkbox`, `Switch`, `Label`, `Field`, `Badge`, `StatusBadge`, `StatusPill`, `Card`, `CardHeader`, `CardTitle`, `CardDescription`, `CardContent`, `CardSection`, `Section`, `SectionHeader`, `SectionContent`, `KpiGrid`, `KpiCard`, `Modal`, `DeleteConfirmModal`, `Dialog`, `DialogTrigger`, `DialogContent`, `DialogHeader`, `DialogFooter`, `DialogTitle`, `DialogDescription`, `EmptyState`, `MobileCard`, `ResponsiveView`, `Skeleton`, `TableSkeleton`, `PageSkeleton`, `DetailPageSkeleton`, `QuotationDetailSkeleton`, `Avatar`, `AvatarImage`, `AvatarFallback`, `TooltipProvider`, `Tooltip`, `TooltipTrigger`, `TooltipContent`, `SearchablePicklist`, `MediaDropzone`, `PageHeader`, `PageLayout`, `AdminShell`, `AuthShell`, `AdminIcons`).
2. **Domain / Commerce Compositions (`@polaris-frame/ui/commerce`)** — Specialized workflows built on top of the core primitives (such as `VariantsSection`). App-specific forms (`ProductForm`, `CollectionForm`) live inside each host application and wire API/database calls into these components.

---

## 1. Visual Tokens & Tailwind CSS (`src/styles/admin.css`)

All `@polaris-frame/ui` components are styled directly with **Tailwind CSS utility classes** (no component-specific `.css` files). `src/styles/admin.css` provides only the `--adm-*` CSS custom property tokens and font stack scoped under `.zg-admin-frame` so admin styles never collide with public storefronts.

In a host Tailwind v4 project, ensure `globals.css` includes `@source "<path-to>/packages/polaris-frame-ui/src";` so Tailwind generates all utility classes used by the package.

### Color & Surface Palette
| Token | Value | Usage |
| :--- | :--- | :--- |
| `--adm-app-bg` | `#0a0a0a` | Outer dark frame & sidebar rail background |
| `--adm-canvas-bg` | `#ffffff` | Main rounded content canvas |
| `--adm-surface-muted` | `#f7f7f7` | Secondary card wells, table headers, subtle containers |
| `--adm-surface-subtle` | `#f2f2f2` | Hover states, subtle icon pills |
| `--adm-text` | `#101010` | Primary headings, labels, input text |
| `--adm-text-muted` | `#616161` | Secondary labels, helper copy, table headers |
| `--adm-text-subtle` | `#8a8a8a` | Placeholders, metadata |
| `--adm-nav-text` | `#e3e3e3` | Active/primary sidebar rail items |
| `--adm-nav-muted` | `#9e9e9e` | Inactive sidebar rail items |
| `--adm-border` | `rgba(0, 0, 0, 0.08)` | Hairline borders & dividers |
| `--adm-border-strong` | `rgba(0, 0, 0, 0.14)` | Input & button borders |

**Semantic Accents:**
- **Focus Ring / Interactive Blue:** `#005bd3` (2px ring on focused picklists/inputs)
- **Option / New Tag Badge:** `#d6f2ff` fill with `#0d5c82` text
- **Destructive Pill (`Delete`):** `#fee2e2` fill with `#b91c1c` text (or solid `#b91c1c` on modal confirm)
- **Primary Dark Action (`Save`, `Done`):** `#1a1a1a` / `#303030` fill with `#ffffff` text

### Typography
- **Font Family:** `"Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif`
- **Base Scale:** `13px` size / `20px` line-height / `-0.01em` letter-spacing
- **Tabular Numerals:** Use `font-variant-numeric: tabular-nums` on prices, inventory counts, and metric columns.

### Elevation & Radii
- `--adm-card-shadow`: layered soft ambient shadow + 1px `rgba(0, 0, 0, 0.07)` ring
- `--adm-pill-shadow`: `0 4px 16px rgba(0, 0, 0, 0.08), 0 0 0 1px rgba(0, 0, 0, 0.07)`
- **Radii:** `16px` inner canvas, `12px` cards/modals, `8px` inputs/buttons/dropdown items, `999px` pill badges/CTAs

---

## 2. Component Inventory

### Design System Core (`import { ... } from "@polaris-frame/ui"`)
- **Inputs & Controls:** `Button`, `buttonClasses`, `Input`, `Textarea`, `Select`, `Checkbox`, `Switch`, `Label`, `Field`
- **Feedback, Typography & Containers:** `Badge`, `StatusBadge`, `StatusPill`, `Card`, `CardHeader`, `CardTitle`, `CardDescription`, `CardContent`, `CardSection`, `Section`, `SectionHeader`, `SectionContent`, `KpiGrid`, `KpiCard`, `Avatar`, `AvatarImage`, `AvatarFallback`, `TooltipProvider`, `Tooltip`, `TooltipTrigger`, `TooltipContent`, `Skeleton`, `TableSkeleton`, `PageSkeleton`, `DetailPageSkeleton`, `QuotationDetailSkeleton`
- **Modals & Dialogs:** `Modal`, `DeleteConfirmModal`, `Dialog`, `DialogTrigger`, `DialogContent`, `DialogHeader`, `DialogFooter`, `DialogTitle`, `DialogDescription`
- **Navigation & Layout:** `AdminShell`, `AuthShell`, `PageHeader`, `PageLayout`, `AdminIcons`
- **Interactive Patterns:**
  - `Table`, `TableHeader`, `TableBody`, `TableFooter`, `TableRow`, `TableHead`, `TableCell`, `TableCaption`, `TableCard`, `TableToolbar`, `TableTab`, `TableEmpty`, `EmptyState`, `MobileCard`, `ResponsiveView` — Composable data table primitives with muted `#fafafa` headers, `tabular-nums` support, filter tabs, mobile cards, and empty states.
  - `SearchablePicklist` — Searchable popover with single/multi select, checkboxes, optional color swatches, removable chip tags, and `+ Add new entry`.
  - `MediaDropzone` — Responsive image grid with primary preview, remove action, and pluggable `onUpload(files)` callback.

### Commerce Layer (`import { VariantsSection } from "@polaris-frame/ui/commerce"`)
- `VariantsSection` — Up to 3 product options (`Color`, `Size`, `Fabric`, or custom), searchable option/value picklists with color swatches, and an editable Cartesian variant table with per-variant image upload (`onUploadImage`), price (`currencySymbol`), and inventory.

---

## 3. Usage Rules (Do & Don't)
- **Do** import `@polaris-frame/ui/styles.css` in your admin layout root and wrap content in `<AdminShell>`.
- **Do** compose new pages from `PageHeader`, `Card`, `Field`, `Input`, `Button`, `SearchablePicklist`, and `Modal` instead of inventing ad-hoc CSS classes.
- **Do** keep database, auth, and API fetch calls in the host app — pass data and callbacks (`onUpload`, `onConfirm`, `renderLink`) into `@polaris-frame/ui`.
- **Don't** import `next/link`, `next/navigation`, Drizzle, or Supabase inside `packages/polaris-frame-ui`.
- **Don't** write hand-rolled `.css` files for `@polaris-frame/ui` components — use Tailwind CSS utility classes directly on components.
