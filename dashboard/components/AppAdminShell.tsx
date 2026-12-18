"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  AdminShell,
  ContentIcon,
  GrowthIcon,
  HomeIcon,
  ProductsIcon,
  SettingsIcon,
} from "@polaris-frame/ui";
import "@polaris-frame/ui/styles.css";
import { SidebarDatePicker } from "@/components/SidebarDatePicker";
import { TopLoadingBar, startPageLoader } from "@/components/TopLoadingBar";
import { SelectedDateProvider } from "@/lib/date-state";

export function AppAdminShell({
  children,
  isMock = false,
}: {
  children: React.ReactNode;
  isMock?: boolean;
}) {
  const pathname = usePathname();
  const router = useRouter();

  return (
    <SelectedDateProvider>
      <TopLoadingBar />
      <AdminShell
        currentPath={pathname}
        homePath="/"
        onNavigate={(href) => {
          if (href !== pathname) {
            startPageLoader();
          }
          router.push(href);
        }}
        renderLink={({ href, children: linkChildren, ...rest }) => (
          <Link href={href} prefetch={false} {...rest}>
            {linkChildren}
          </Link>
        )}
      brand={{ name: "Quants", badgeText: isMock ? "MOCK DATA" : "PAPER", href: "/" }}
      searchPlaceholder="Jump to section..."
      navItems={[
        { label: "Portfolio", href: "/", icon: <HomeIcon /> },
        { label: "Watchlist", href: "/watchlist", icon: <ProductsIcon /> },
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
        { label: "Report", href: "/report", icon: <ProductsIcon /> },
        { label: "Review", href: "/review", icon: <ContentIcon /> },
        { label: "Profile", href: "/profile", icon: <SettingsIcon /> },
      ]}
        statusBox={{
          text: "Paper Trading · CNC Delivery · NSE · Not Financial Advice",
          footerSlot: <SidebarDatePicker />,
        }}
    >
      <div className="mx-auto max-w-[1280px] space-y-5">
        {isMock && (
          <div className="border border-gold/40 bg-gold/10 px-3.5 py-2 text-[12px] font-mono text-gold flex items-center justify-between gap-2">
            <span>
              MOCK DATA MODE ACTIVE (IS_MOCK=true) — All market prices, news, and LLM responses are simulated fixtures.
            </span>
            <span className="shrink-0 font-semibold">MOCK DATA</span>
          </div>
        )}
        {children}
      </div>
      </AdminShell>
    </SelectedDateProvider>
  );
}
