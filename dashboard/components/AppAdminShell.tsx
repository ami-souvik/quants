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
        { label: "Portfolio", href: "/", icon: <HomeIcon /> },
        { label: "Watchlist", href: "/watchlist", icon: <ProductsIcon /> },
        { label: "Decisions", href: "/decisions", icon: <OrdersIcon /> },
        { label: "Review", href: "/review", icon: <ContentIcon /> },
        { label: "Analytics", href: "/metrics", icon: <GrowthIcon /> },
        { label: "Logs", href: "/logs", icon: <ContentIcon /> },
        { label: "Report", href: "/report", icon: <ProductsIcon /> },
        { label: "System", href: "/how-it-works", icon: <SettingsIcon /> },
      ]}
      settingsItem={{
        label: "Profile",
        href: "/profile",
        icon: <SettingsIcon />,
      }}
      commandLinks={[
        { label: "Portfolio", href: "/", section: "Overview" },
        { label: "Watchlist", href: "/watchlist", section: "Discovery" },
        { label: "Decisions", href: "/decisions", section: "Trading" },
        { label: "Weekly Review", href: "/review", section: "Learning" },
        { label: "Analytics", href: "/metrics", section: "Metrics" },
        { label: "Daily Run Logs", href: "/logs", section: "Operations" },
        { label: "Daily Run Report", href: "/report", section: "Operations" },
        { label: "System & Rules", href: "/how-it-works", section: "System" },
        { label: "Investor Profile", href: "/profile", section: "Settings" },
      ]}
      mobileDockItems={[
        { label: "Portfolio", href: "/", icon: <HomeIcon /> },
        { label: "Watchlist", href: "/watchlist", icon: <ProductsIcon /> },
        { label: "Decisions", href: "/decisions", icon: <OrdersIcon /> },
        { label: "Review", href: "/review", icon: <ContentIcon /> },
        { label: "Profile", href: "/profile", icon: <SettingsIcon /> },
      ]}
      statusBox={{
        text: "Paper Trading · CNC Delivery · NSE · Not Financial Advice",
      }}
    >
      <div className="mx-auto max-w-[1280px] space-y-5">{children}</div>
    </AdminShell>
  );
}
