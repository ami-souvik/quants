# @polaris-frame/ui

A reusable React + Tailwind CSS v4 design system modeled after the **Shopify Polaris 2026 Dark-Frame** admin aesthetic.

It is split into two layers so you can use the core primitives in any SaaS, CRM, CMS, or internal dashboard—and opt into commerce blocks only when needed:

- **Core Design System (`@polaris-frame/ui`):** `AdminShell`, `AuthShell`, `PageHeader`, `PageLayout`, `Card`, `CardHeader`, `CardTitle`, `CardDescription`, `CardContent`, `CardSection`, `Section`, `SectionHeader`, `SectionContent`, `KpiGrid`, `KpiCard`, `Table`, `TableHeader`, `TableBody`, `TableFooter`, `TableRow`, `TableHead`, `TableCell`, `TableCaption`, `TableCard`, `TableToolbar`, `TableTab`, `TableEmpty`, `EmptyState`, `MobileCard`, `ResponsiveView`, `Button`, `buttonClasses`, `Field`, `Label`, `Input`, `Textarea`, `Select`, `Checkbox`, `Switch`, `Badge`, `StatusBadge`, `StatusPill`, `Avatar`, `Tooltip`, `Skeleton`, `Modal`, `DeleteConfirmModal`, `Dialog`, `SearchablePicklist`, `MediaDropzone`, and `AdminIcons`.
- **Commerce Layer (`@polaris-frame/ui/commerce`):** `VariantsSection`.

See [DESIGN.md](./DESIGN.md) for full visual tokens, typography, elevation, and component guidelines.

---

## Prerequisites

- **React** `18+` or `19+` (`react`, `react-dom`)
- **Tailwind CSS v4** (`tailwindcss`, `@tailwindcss/postcss`)

---

## Installation

### Option A: Install via npm

1. Install the package and Tailwind CSS v4 (if not already installed):
   ```bash
   npm install @polaris-frame/ui
   npm install -D tailwindcss @tailwindcss/postcss
   ```
2. Add Tailwind's `@source` directive in your global CSS file (e.g. `src/app/globals.css`) so Tailwind scans the package's utility classes:
   ```css
   @import "tailwindcss";
   @source "../node_modules/@polaris-frame/ui";
   ```
   > **Tip (preserving existing non-Tailwind storefront CSS):** If your app has an existing storefront stylesheet that should not receive Tailwind Preflight resets, import only `theme` and `utilities`:
   > ```css
   > @layer theme, base, components, utilities;
   > @import "tailwindcss/theme.css" layer(theme);
   > @import "tailwindcss/utilities.css" layer(utilities);
   > @source "../node_modules/@polaris-frame/ui";
   > ```

---

### Option B: Manually Copy `packages/polaris-frame-ui`

1. Copy the `packages/polaris-frame-ui` folder into your target project at `packages/polaris-frame-ui`.
2. Enable npm workspaces in your root `package.json`:
   ```json
   {
     "workspaces": ["packages/*"],
     "dependencies": {
       "@polaris-frame/ui": "*"
     },
     "scripts": {
       "ui:check": "npm --workspace=@polaris-frame/ui run typecheck",
       "ui:build": "npm --workspace=@polaris-frame/ui run build"
     }
   }
   ```
3. Add TypeScript path aliases in your root `tsconfig.json`:
   ```json
   {
     "compilerOptions": {
       "paths": {
         "@polaris-frame/ui": ["./packages/polaris-frame-ui/src/index.ts"],
         "@polaris-frame/ui/commerce": ["./packages/polaris-frame-ui/src/commerce/index.ts"],
         "@polaris-frame/ui/styles.css": ["./packages/polaris-frame-ui/src/styles/admin.css"]
       }
     }
   }
   ```
4. If using **Next.js**, transpile the local workspace package in `next.config.ts`:
   ```ts
   import type { NextConfig } from "next";

   const nextConfig: NextConfig = {
     transpilePackages: ["@polaris-frame/ui"],
   };

   export default nextConfig;
   ```
5. Register the package source in your global CSS file (e.g. `src/app/globals.css`):
   ```css
   @layer theme, base, components, utilities;
   @import "tailwindcss/theme.css" layer(theme);
   @import "tailwindcss/utilities.css" layer(utilities);
   @source "../../packages/polaris-frame-ui/src";
   ```
6. Run `npm install` at the repo root to link the workspace package.

---

## Quick Start

### 1. Import the Token Stylesheet & Wrap with `AdminShell`

`AdminShell` is framework-agnostic—pass your router's link component and navigation callback (`Next.js` example below):

```tsx
"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  AdminShell,
  HomeIcon,
  OrdersIcon,
  ProductsIcon,
  SettingsIcon,
} from "@polaris-frame/ui";
import "@polaris-frame/ui/styles.css";

export function AppAdminShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();

  return (
    <AdminShell
      currentPath={pathname}
      onNavigate={(href) => router.push(href)}
      renderLink={({ href, children: linkChildren, ...rest }) => (
        <Link href={href} {...rest}>
          {linkChildren}
        </Link>
      )}
      brand={{ name: "My App", badgeText: "APP", href: "/admin" }}
      navItems={[
        { label: "Home", href: "/admin", icon: <HomeIcon /> },
        { label: "Orders", href: "/admin/orders", icon: <OrdersIcon /> },
        { label: "Products", href: "/admin/products", icon: <ProductsIcon /> },
      ]}
      settingsItem={{
        label: "Settings",
        href: "/admin/settings",
        icon: <SettingsIcon />,
      }}
    >
      {children}
    </AdminShell>
  );
}
```

### 2. Compose Pages Using Core Design Primitives

```tsx
import {
  Badge,
  Button,
  Card,
  Field,
  Input,
  PageHeader,
  SearchablePicklist,
} from "@polaris-frame/ui";

export function ExamplePage() {
  return (
    <div className="mx-auto max-w-4xl space-y-4">
      <PageHeader
        title="Team Settings"
        badge={{ label: "Active", tone: "success" }}
        actions={<Button variant="primary">Save changes</Button>}
      />

      <Card title="General" subtitle="Basic workspace details">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Workspace name" required>
            <Input placeholder="Acme Corp" />
          </Field>
          <Field label="Price">
            <Input prefix="AED" type="number" defaultValue="100" />
          </Field>
        </div>
      </Card>
    </div>
  );
}
```

### 3. Use Commerce Components (`@polaris-frame/ui/commerce`)

```tsx
import { VariantsSection } from "@polaris-frame/ui/commerce";

<VariantsSection
  options={options}
  variants={variants}
  basePrice={129}
  baseSku="SKU-001"
  baseInventory={10}
  currencySymbol="AED"
  locationName="Shop location"
  onUploadImage={async (file) => {
    // Upload to Supabase / S3 / Cloudinary and return public URL
    return await uploadFileAndGetUrl(file);
  }}
  onChange={(nextOptions, nextVariants) => {
    setOptions(nextOptions);
    setVariants(nextVariants);
  }}
/>
```

---

## Guide for AI Coding Agents

When working in a project that uses `@polaris-frame/ui`:
1. Read [DESIGN.md](./DESIGN.md) before creating or editing UI components.
2. Always prefer `@polaris-frame/ui` primitives (`Button`, `Field`, `Input`, `Card`, `Modal`, `DeleteConfirmModal`, `SearchablePicklist`, `MediaDropzone`, `PageHeader`) over writing raw HTML elements or custom CSS classes.
3. Style any new package components strictly with **Tailwind CSS utility classes**—do not add hand-written component `.css` files.
4. Keep database queries, API fetches, auth, and storage SDKs in the host application; pass callbacks (`onUpload`, `onConfirm`, `renderLink`) into `@polaris-frame/ui`.
5. Run `npm run ui:check && npm run ui:build` after modifying files inside `packages/polaris-frame-ui`.
