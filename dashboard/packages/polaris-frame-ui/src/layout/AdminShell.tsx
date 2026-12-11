"use client";

import React, { useEffect, useState } from "react";
import {
  BellIcon,
  SearchIcon,
  SettingsIcon,
  ShopifyBagIcon,
  SidekickBadgeIcon,
  StoreIcon,
} from "../icons/AdminIcons";

export interface AdminNavSubItem {
  label: string;
  href: string;
}

export interface AdminNavItem {
  label: string;
  href: string;
  icon: React.ReactNode;
  subItems?: AdminNavSubItem[];
}

export interface AdminCommandLink {
  label: string;
  href: string;
  section: string;
}

export interface AdminSalesChannel {
  label: string;
  href: string;
  previewHref?: string;
  previewLabel?: string;
  icon?: React.ReactNode;
}

export interface AdminLinkRenderProps {
  href: string;
  className?: string;
  title?: string;
  style?: React.CSSProperties;
  target?: string;
  rel?: string;
  "aria-label"?: string;
  onClick?: () => void;
  children: React.ReactNode;
}

export interface AdminShellProps {
  children: React.ReactNode;
  currentPath: string;
  homePath?: string;
  onNavigate?: (href: string) => void;
  renderLink?: (props: AdminLinkRenderProps) => React.ReactNode;
  brand?: {
    name: string;
    badgeText?: string;
    href?: string;
    icon?: React.ReactNode;
  };
  navItems: AdminNavItem[];
  salesChannels?: AdminSalesChannel[];
  settingsItem?: {
    label: string;
    href: string;
    icon?: React.ReactNode;
  };
  commandLinks?: AdminCommandLink[];
  mobileDockItems?: {
    label: string;
    href: string;
    icon: React.ReactNode;
  }[];
  statusBox?: {
    text: string;
    primaryActionLabel?: string;
    primaryActionHref?: string;
    footerSlot?: React.ReactNode;
  };
  assistant?: {
    enabled?: boolean;
    label?: string;
    title?: string;
    placeholder?: string;
    onAsk?: (prompt: string) => Promise<string> | string;
  };
  searchPlaceholder?: string;
}

function defaultRenderLink(props: AdminLinkRenderProps) {
  return <a {...props}>{props.children}</a>;
}

export function AdminShell({
  children,
  currentPath,
  homePath = "/admin",
  onNavigate,
  renderLink = defaultRenderLink,
  brand = { name: "Admin", badgeText: "ADM", href: "/admin" },
  navItems,
  salesChannels = [],
  settingsItem,
  commandLinks = [],
  mobileDockItems = [],
  statusBox,
  assistant,
  searchPlaceholder = "Search sections...",
}: AdminShellProps) {
  const [collapsed, setCollapsed] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [sidekickOpen, setSidekickOpen] = useState(false);
  const [sidekickPrompt, setSidekickPrompt] = useState("");
  const [sidekickReply, setSidekickReply] = useState<string | null>(null);

  const isHome = currentPath === homePath;
  const brandHref = brand.href ?? homePath;

  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setSearchOpen((prev) => !prev);
      } else if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "b") {
        e.preventDefault();
        setCollapsed((prev) => !prev);
      } else if (e.key === "Escape") {
        setSearchOpen(false);
        setMobileMenuOpen(false);
        setSidekickOpen(false);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const filteredCommands = commandLinks.filter((item) =>
    item.label.toLowerCase().includes(searchQuery.trim().toLowerCase())
  );

  async function handleAssistantSubmit(e: React.FormEvent) {
    e.preventDefault();
    const q = sidekickPrompt.trim();
    if (!q || !assistant?.onAsk) return;
    const reply = await assistant.onAsk(q);
    setSidekickReply(reply);
  }

  return (
    <div className="zg-admin-frame relative flex min-h-screen w-full bg-[#0a0a0a] [background-image:radial-gradient(280px_180px_at_8%_100%,rgba(44,114,44,0.32),transparent_74%)] text-[13px] leading-5 tracking-[-0.01em] text-[#101010] antialiased">
      <aside
        className={`hidden md:flex sticky top-0 h-screen flex-col overflow-y-auto text-[#e3e3e3] transition-[width] duration-200 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden ${
          collapsed
            ? "w-[60px] flex-[0_0_60px] px-2 py-3"
            : "w-[220px] flex-[0_0_220px] px-2.5 py-3"
        }`}
        aria-label="Admin navigation"
      >
        <div className="flex items-center justify-between px-1 pb-2.5 pt-0.5">
          {renderLink({
            href: brandHref,
            className:
              "inline-flex items-center gap-2 text-sm font-semibold text-white no-underline",
            title: `${brand.name} Admin`,
            children: (
              <>
                {brand.icon ?? <ShopifyBagIcon size={20} />}
                {!collapsed ? <span>{brand.name}</span> : null}
              </>
            ),
          })}

          <button
            type="button"
            className="inline-flex h-7 w-7 cursor-pointer items-center justify-center rounded-lg border-0 bg-transparent text-[#9e9e9e] hover:bg-white/10 hover:text-white"
            aria-label={collapsed ? "Expand navigation" : "Collapse navigation"}
            title="Toggle navigation (Cmd+B)"
            onClick={() => setCollapsed((prev) => !prev)}
          >
            <svg
              width="15"
              height="15"
              viewBox="0 0 16 16"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.5"
            >
              <rect x="2" y="2.5" width="12" height="11" rx="2" />
              <path d="M6 2.5V13.5" />
            </svg>
          </button>
        </div>

        {!collapsed ? (
          <button
            type="button"
            className="mb-2.5 flex w-full cursor-pointer items-center justify-between rounded-lg border border-white/10 bg-[#171717] px-2.5 py-1.5 text-xs text-[#9e9e9e] hover:border-white/20 hover:text-[#e3e3e3]"
            onClick={() => setSearchOpen(true)}
          >
            <span className="inline-flex items-center gap-2">
              <SearchIcon size={14} />
              <span>Search</span>
            </span>
            <span className="rounded bg-white/10 px-1.5 py-0.5 text-[10.5px] font-medium text-[#b8b8b8]">
              ⌘K
            </span>
          </button>
        ) : (
          <button
            type="button"
            className="mb-2.5 inline-flex h-7 w-full cursor-pointer items-center justify-center rounded-lg border-0 bg-transparent text-[#9e9e9e] hover:bg-white/10 hover:text-white"
            aria-label="Search admin"
            onClick={() => setSearchOpen(true)}
          >
            <SearchIcon size={15} />
          </button>
        )}

        <nav className="flex flex-1 flex-col gap-0.5">
          {navItems.map((item) => {
            const active =
              item.href === homePath
                ? currentPath === homePath
                : currentPath.startsWith(item.href);

            return (
              <div key={item.href}>
                {renderLink({
                  href: item.href,
                  className: `flex items-center justify-between rounded-lg px-2.5 py-1.5 text-[13px] font-medium no-underline transition-colors ${
                    active
                      ? "bg-[#262626] text-white"
                      : "text-[#c5c5c5] hover:bg-white/7 hover:text-white"
                  }`,
                  title: collapsed ? item.label : undefined,
                  children: (
                    <span className="inline-flex items-center gap-2.5">
                      {item.icon}
                      {!collapsed ? <span>{item.label}</span> : null}
                    </span>
                  ),
                })}
                {active && item.subItems && !collapsed ? (
                  <div className="ml-6 mt-0.5 flex flex-col gap-0.5 border-l border-white/12 pl-2.5">
                    {item.subItems.map((sub) =>
                      renderLink({
                        href: sub.href,
                        className:
                          "rounded-md px-2 py-1 text-[12.5px] text-[#a3a3a3] no-underline hover:bg-white/6 hover:text-white",
                        children: sub.label,
                      })
                    )}
                  </div>
                ) : null}
              </div>
            );
          })}

          {salesChannels.length > 0 && !collapsed ? (
            <div className="px-2.5 pb-1 pt-3.5 text-[11px] font-semibold uppercase tracking-[0.04em] text-[#8a8a8a]">
              Sales channels
            </div>
          ) : null}

          {salesChannels.map((ch) => (
            <div
              key={ch.href}
              className="flex items-center gap-1"
            >
              {renderLink({
                href: ch.href,
                className: `flex flex-1 items-center justify-between rounded-lg px-2.5 py-1.5 text-[13px] font-medium no-underline transition-colors ${
                  currentPath.startsWith(ch.href)
                    ? "bg-[#262626] text-white"
                    : "text-[#c5c5c5] hover:bg-white/7 hover:text-white"
                }`,
                title: collapsed ? ch.label : undefined,
                children: (
                  <span className="inline-flex items-center gap-2.5">
                    {ch.icon ?? <StoreIcon />}
                    {!collapsed ? <span>{ch.label}</span> : null}
                  </span>
                ),
              })}
              {!collapsed && ch.previewHref
                ? renderLink({
                    href: ch.previewHref,
                    target: "_blank",
                    rel: "noreferrer",
                    className:
                      "inline-flex h-7 w-7 cursor-pointer items-center justify-center rounded-lg border-0 bg-transparent text-[#9e9e9e] hover:bg-white/10 hover:text-white",
                    title: ch.previewLabel ?? `View ${ch.label}`,
                    "aria-label": ch.previewLabel ?? `View ${ch.label}`,
                    children: (
                      <svg
                        width="14"
                        height="14"
                        viewBox="0 0 20 20"
                        fill="none"
                        stroke="currentColor"
                        strokeWidth="1.6"
                      >
                        <path d="M2.5 10C4.5 6.5 7 5 10 5C13 5 15.5 6.5 17.5 10C15.5 13.5 13 15 10 15C7 15 4.5 13.5 2.5 10Z" />
                        <circle cx="10" cy="10" r="2.2" />
                      </svg>
                    ),
                  })
                : null}
            </div>
          ))}
        </nav>

        <div className="mt-auto flex flex-col gap-2 pt-3">
          {settingsItem
            ? renderLink({
                href: settingsItem.href,
                className: `flex items-center justify-between rounded-lg px-2.5 py-1.5 text-[13px] font-medium no-underline transition-colors ${
                  currentPath.startsWith(settingsItem.href)
                    ? "bg-[#262626] text-white"
                    : "text-[#c5c5c5] hover:bg-white/7 hover:text-white"
                }`,
                title: collapsed ? settingsItem.label : undefined,
                children: (
                  <span className="inline-flex items-center gap-2.5">
                    {settingsItem.icon ?? <SettingsIcon />}
                    {!collapsed ? <span>{settingsItem.label}</span> : null}
                  </span>
                ),
              })
            : null}

          {!collapsed ? (
            <>
              <div className="flex items-center justify-between rounded-lg px-2.5 py-1.5 text-[#e3e3e3]">
                <span className="inline-flex items-center gap-2 text-[12.5px] font-medium">
                  <span className="inline-flex h-5 w-6 items-center justify-center rounded-md bg-[#95bf47] text-[10px] font-bold text-[#101010]">
                    {brand.badgeText ?? brand.name.slice(0, 3).toUpperCase()}
                  </span>
                  <span>{brand.name}</span>
                </span>
                <BellIcon size={15} />
              </div>

              {statusBox ? (
                <div className="rounded-xl border border-white/10 bg-[#171717] p-2.5">
                  <p className="m-0 mb-2 truncate text-[11.5px] text-[#b3b3b3]">
                    {statusBox.text}
                  </p>
                  <div className="flex flex-col gap-1.5">
                    {statusBox.primaryActionLabel && statusBox.primaryActionHref
                      ? renderLink({
                          href: statusBox.primaryActionHref,
                          className:
                            "block rounded-full bg-white px-2.5 py-1.5 text-center text-xs font-semibold text-[#101010] no-underline hover:bg-[#f2f2f2]",
                          children: statusBox.primaryActionLabel,
                        })
                      : null}
                    {statusBox.footerSlot}
                  </div>
                </div>
              ) : null}
            </>
          ) : null}
        </div>
      </aside>

      <main className="my-0 md:my-2 md:mr-2 flex min-h-screen md:min-h-[calc(100vh-16px)] min-w-0 flex-1 flex-col overflow-hidden bg-white md:rounded-2xl shadow-[0_0_0_1px_rgba(255,255,255,0.08)]">
        <div className="flex md:hidden items-center justify-between border-b border-black/8 bg-white px-3.5 py-2.5">
          {renderLink({
            href: brandHref,
            className:
              "inline-flex items-center gap-2 font-semibold text-[#101010] no-underline",
            children: (
              <>
                <span className="inline-flex h-5 w-6 items-center justify-center rounded-md bg-[#95bf47] text-[10px] font-bold text-[#101010]">
                  {brand.badgeText ?? brand.name.slice(0, 3).toUpperCase()}
                </span>
                <span>{brand.name}</span>
              </>
            ),
          })}
          {statusBox?.primaryActionHref
            ? renderLink({
                href: statusBox.primaryActionHref,
                className:
                  "inline-flex h-7 items-center rounded-lg border border-black/15 bg-white px-2.5 text-xs font-medium text-[#101010] no-underline",
                children: "Storefront",
              })
            : null}
        </div>

        <div className="mx-auto w-full max-w-[1240px] flex-1 overflow-y-auto px-4 pb-24 pt-4 md:px-6 md:py-5">
          {children}
        </div>
      </main>

      {assistant?.enabled && !isHome ? (
        <button
          type="button"
          className="hidden md:flex fixed bottom-5 left-1/2 z-30 w-[340px] -translate-x-1/2 cursor-pointer items-center gap-2.5 rounded-full border-0 bg-white px-3.5 py-2 text-left shadow-[0_4px_16px_rgba(0,0,0,0.08),0_0_0_1px_rgba(0,0,0,0.07)]"
          onClick={() => setSidekickOpen(true)}
        >
          <SidekickBadgeIcon size={20} />
          <span className="flex-1 text-[13px] text-[#707070]">
            {assistant.label ?? "Work with Sidekick"}
          </span>
          <span className="text-xs text-[#8a8a8a]">Ask AI</span>
        </button>
      ) : null}

      <div
        className="fixed bottom-3.5 left-1/2 z-30 flex md:hidden -translate-x-1/2 items-center gap-2"
        aria-label="Quick links"
      >
        <button
          type="button"
          className="inline-flex h-10 w-10 cursor-pointer items-center justify-center rounded-full border-0 bg-white text-[#101010] shadow-[0_4px_16px_rgba(0,0,0,0.12),0_0_0_1px_rgba(0,0,0,0.08)]"
          aria-label="Search"
          onClick={() => setSearchOpen(true)}
        >
          <SearchIcon size={17} />
        </button>

        <nav className="flex h-10 items-center gap-1 rounded-full bg-white px-2 shadow-[0_4px_16px_rgba(0,0,0,0.12),0_0_0_1px_rgba(0,0,0,0.08)]">
          {mobileDockItems.map((item) => {
            const isItemActive =
              item.href === homePath
                ? currentPath === homePath
                : currentPath.startsWith(item.href);
            return renderLink({
              href: item.href,
              className: `inline-flex h-8 w-9 items-center justify-center rounded-full no-underline ${
                isItemActive
                  ? "bg-[#101010] text-white"
                  : "text-[#616161]"
              }`,
              "aria-label": item.label,
              children: item.icon,
            });
          })}
          <button
            type="button"
            className="inline-flex h-8 w-9 cursor-pointer items-center justify-center rounded-full border-0 bg-transparent text-[#616161]"
            aria-label="Menu"
            onClick={() => setMobileMenuOpen(true)}
          >
            <svg
              width="18"
              height="18"
              viewBox="0 0 20 20"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.7"
              strokeLinecap="round"
            >
              <path d="M3.5 5.5H16.5M3.5 10H16.5M3.5 14.5H16.5" />
            </svg>
          </button>
        </nav>

        {assistant?.enabled ? (
          <button
            type="button"
            className="inline-flex h-10 w-10 cursor-pointer items-center justify-center rounded-full border-0 bg-white shadow-[0_4px_16px_rgba(0,0,0,0.12),0_0_0_1px_rgba(0,0,0,0.08)]"
            aria-label="Assistant"
            onClick={() => setSidekickOpen(true)}
          >
            <SidekickBadgeIcon size={20} />
          </button>
        ) : null}
      </div>

      {searchOpen ? (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Search admin"
          onClick={() => setSearchOpen(false)}
        >
          <div
            className="w-full max-w-[520px] overflow-hidden rounded-2xl bg-white shadow-[0_20px_48px_rgba(0,0,0,0.22),0_0_0_1px_rgba(0,0,0,0.08)]"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center gap-2.5 border-b border-black/8 px-4 py-3">
              <SearchIcon size={16} />
              <input
                autoFocus
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder={searchPlaceholder}
                className="flex-1 border-0 bg-transparent text-sm text-[#101010] outline-none"
              />
              <button
                type="button"
                className="h-6 cursor-pointer rounded-md border border-black/12 bg-[#f7f7f7] px-2 text-[11px] text-[#616161]"
                onClick={() => setSearchOpen(false)}
              >
                Esc
              </button>
            </div>
            <div className="max-h-[340px] overflow-y-auto p-2">
              {filteredCommands.map((item) => (
                <button
                  key={item.href}
                  type="button"
                  onClick={() => {
                    setSearchOpen(false);
                    setSearchQuery("");
                    if (onNavigate) {
                      onNavigate(item.href);
                    } else {
                      window.location.href = item.href;
                    }
                  }}
                  className="flex w-full cursor-pointer items-center justify-between rounded-[10px] border-0 bg-transparent px-3 py-2 text-left hover:bg-[#f7f7f7]"
                >
                  <span className="font-medium text-[#101010]">
                    {item.label}
                  </span>
                  <span className="text-[11.5px] text-[#7a7a7a]">
                    {item.section}
                  </span>
                </button>
              ))}
            </div>
          </div>
        </div>
      ) : null}

      {mobileMenuOpen ? (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Admin menu"
          onClick={() => setMobileMenuOpen(false)}
        >
          <div
            className="w-full max-w-[460px] rounded-2xl bg-white p-3.5 shadow-[0_20px_48px_rgba(0,0,0,0.22),0_0_0_1px_rgba(0,0,0,0.08)]"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="mb-2.5 flex items-center justify-between">
              <strong className="text-sm">{brand.name} Admin</strong>
              <button
                type="button"
                className="h-7 cursor-pointer rounded-lg border border-black/12 bg-[#f7f7f7] px-2.5 text-xs text-[#101010]"
                onClick={() => setMobileMenuOpen(false)}
              >
                Close
              </button>
            </div>
            <div className="grid grid-cols-2 gap-2">
              {commandLinks.map((item) =>
                renderLink({
                  href: item.href,
                  onClick: () => setMobileMenuOpen(false),
                  className:
                    "rounded-[10px] bg-[#f6f6f6] px-3 py-2.5 text-[13px] font-medium text-[#101010] no-underline hover:bg-[#ececec]",
                  children: item.label,
                })
              )}
            </div>
          </div>
        </div>
      ) : null}

      {assistant?.enabled && sidekickOpen ? (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4"
          role="dialog"
          aria-modal="true"
          aria-label={assistant.title ?? "Assistant"}
          onClick={() => setSidekickOpen(false)}
        >
          <div
            className="w-full max-w-[480px] rounded-2xl bg-white p-4 shadow-[0_20px_48px_rgba(0,0,0,0.22),0_0_0_1px_rgba(0,0,0,0.08)]"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="mb-3 flex items-center justify-between">
              <span className="inline-flex items-center gap-2 text-sm font-semibold">
                <SidekickBadgeIcon size={20} />
                {assistant.title ?? `Sidekick for ${brand.name}`}
              </span>
              <button
                type="button"
                className="h-7 cursor-pointer rounded-lg border border-black/12 bg-[#f7f7f7] px-2.5 text-xs text-[#101010]"
                onClick={() => setSidekickOpen(false)}
              >
                Close
              </button>
            </div>
            <form onSubmit={handleAssistantSubmit} className="flex gap-2">
              <input
                autoFocus
                type="text"
                value={sidekickPrompt}
                onChange={(e) => setSidekickPrompt(e.target.value)}
                placeholder={assistant.placeholder ?? "Ask a question..."}
                className="h-9 flex-1 rounded-lg border border-black/15 bg-white px-2.5 text-[13px] text-[#101010] outline-none focus:border-[#005bd3]"
              />
              <button
                type="submit"
                className="h-9 cursor-pointer rounded-lg border-0 bg-[#1a1a1a] px-3.5 text-[13px] font-medium text-white hover:bg-[#303030]"
              >
                Ask
              </button>
            </form>
            {sidekickReply ? (
              <div className="mt-3 rounded-xl bg-[#f7f7f7] p-3 text-[13px] leading-[19px] text-[#101010]">
                {sidekickReply}
              </div>
            ) : null}
          </div>
        </div>
      ) : null}
    </div>
  );
}
