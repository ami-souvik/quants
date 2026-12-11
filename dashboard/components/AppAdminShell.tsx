"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  AdminShell,
  ContentIcon,
  GrowthIcon,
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
      homePath="/"
      onNavigate={(href) => router.push(href)}
      renderLink={({ href, children: linkChildren, ...rest }) => (
        <Link href={href} {...rest}>
          {linkChildren}
        </Link>
      )}
      brand={{ name: "Quants", badgeText: "PAPER", href: "/" }}
      searchPlaceholder="Jump to section..."
      navItems={[
        { label: "Dashboard", href: "/", icon: <HomeIcon /> },
        { label: "Decisions", href: "/decisions", icon: <OrdersIcon /> },
        { label: "Analytics", href: "/metrics", icon: <GrowthIcon /> },
        { label: "Logs", href: "/logs", icon: <ContentIcon /> },
        { label: "Report", href: "/report", icon: <ProductsIcon /> },
      ]}
      settingsItem={{
        label: "System",
        href: "/how-it-works",
        icon: <SettingsIcon />,
      }}
      commandLinks={[
        { label: "Portfolio Dashboard", href: "/", section: "Overview" },
        { label: "Agent Decision Log", href: "/decisions", section: "Trading" },
        { label: "Performance Analytics", href: "/metrics", section: "Metrics" },
        { label: "Daily Run Logs", href: "/logs", section: "Operations" },
        { label: "Daily Run Report", href: "/report", section: "Operations" },
        { label: "How It Works", href: "/how-it-works", section: "System" },
      ]}
      mobileDockItems={[
        { label: "Home", href: "/", icon: <HomeIcon /> },
        { label: "Decisions", href: "/decisions", icon: <OrdersIcon /> },
        { label: "Analytics", href: "/metrics", icon: <GrowthIcon /> },
        { label: "Report", href: "/report", icon: <ProductsIcon /> },
      ]}
      statusBox={{
        text: "Phase 1 · Paper Trading · NSE Nifty 50 · Not Financial Advice",
      }}
    >
      <div className="mx-auto max-w-[1280px] space-y-5">{children}</div>
    </AdminShell>
  );
}
