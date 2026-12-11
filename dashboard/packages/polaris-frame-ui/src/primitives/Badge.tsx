"use client";

import React from "react";

export type BadgeTone =
  | "neutral"
  | "success"
  | "warning"
  | "critical"
  | "info"
  | "purple"
  | "pink";

export interface BadgeProps {
  tone?: BadgeTone;
  dot?: boolean;
  children: React.ReactNode;
  className?: string;
}

const TONE_CLASSES: Record<BadgeTone, string> = {
  neutral: "bg-[#f2f2f2] text-[#616161]",
  success: "bg-[#dcfce7] text-[#166534]",
  warning: "bg-[#fef3c7] text-[#92400e]",
  critical: "bg-[#fee2e2] text-[#b91c1c]",
  info: "bg-[#d6f2ff] text-[#0d5c82]",
  purple: "bg-[#f3e8ff] text-[#7c3aed]",
  pink: "bg-[#fce7f3] text-[#db2777]",
};

const DOT_CLASSES: Record<BadgeTone, string> = {
  neutral: "bg-[#616161]",
  success: "bg-[#166534]",
  warning: "bg-[#92400e]",
  critical: "bg-[#b91c1c]",
  info: "bg-[#0d5c82]",
  purple: "bg-[#7c3aed]",
  pink: "bg-[#db2777]",
};

export function Badge({
  tone = "neutral",
  dot = false,
  children,
  className = "",
}: BadgeProps) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-xs font-medium leading-4 ${TONE_CLASSES[tone]} ${className}`.trim()}
    >
      {dot ? (
        <span
          className={`h-1.5 w-1.5 shrink-0 rounded-full ${DOT_CLASSES[tone]}`}
        />
      ) : null}
      {children}
    </span>
  );
}

export type StatusBadgeVariant =
  | "purple"
  | "yellow"
  | "blue"
  | "pink"
  | "green"
  | "zinc"
  | "red";

const STATUS_VARIANT_TO_TONE: Record<StatusBadgeVariant, BadgeTone> = {
  purple: "purple",
  yellow: "warning",
  blue: "info",
  pink: "pink",
  green: "success",
  zinc: "neutral",
  red: "critical",
};

export interface StatusBadgeProps {
  label: string;
  variant?: StatusBadgeVariant;
  tone?: BadgeTone;
  dot?: boolean;
  className?: string;
}

/**
 * Status pill with optional leading indicator dot for workflow/entity states.
 */
export function StatusBadge({
  label,
  variant = "zinc",
  tone,
  dot = true,
  className = "",
}: StatusBadgeProps) {
  const resolvedTone = tone ?? STATUS_VARIANT_TO_TONE[variant];
  return (
    <Badge tone={resolvedTone} dot={dot} className={className}>
      {label}
    </Badge>
  );
}

export interface StatusPillProps {
  dot?: "green" | "warning" | "critical" | "neutral";
  children: React.ReactNode;
  className?: string;
}

const PILL_DOT_COLORS: Record<NonNullable<StatusPillProps["dot"]>, string> = {
  green: "bg-[#16a34a]",
  warning: "bg-[#d97706]",
  critical: "bg-[#dc2626]",
  neutral: "bg-[#7a7a7a]",
};

/**
 * Compact header status indicator pill (e.g. "Storefront live", "Last 30 days").
 */
export function StatusPill({
  dot,
  children,
  className = "",
}: StatusPillProps) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border border-black/10 bg-[#f7f7f7] px-2.5 py-1 text-xs font-medium text-[#303030] ${className}`.trim()}
    >
      {dot ? (
        <span
          className={`h-2 w-2 shrink-0 rounded-full ${PILL_DOT_COLORS[dot]}`}
        />
      ) : null}
      {children}
    </span>
  );
}
