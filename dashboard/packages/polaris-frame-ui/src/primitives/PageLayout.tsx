"use client";

import React from "react";
import { PageHeader, type PageHeaderProps } from "./PageHeader";

export interface PageLayoutProps extends Omit<PageHeaderProps, "subtitle"> {
  /** Secondary text rendered below the page title. */
  subtitle?: React.ReactNode;
  /** Alias for `subtitle` used across app-level pages. */
  description?: React.ReactNode;
  /** Optional max-width preset for centered page layouts. */
  maxWidth?: "none" | "4xl" | "5xl" | "6xl" | "7xl";
  /** Optional class name for the outer page container. */
  className?: string;
  /** Optional class name forwarded to `PageHeader`. */
  headerClassName?: string;
  children?: React.ReactNode;
}

const MAX_WIDTH_CLASSES: Record<
  NonNullable<PageLayoutProps["maxWidth"]>,
  string
> = {
  none: "",
  "4xl": "mx-auto max-w-4xl",
  "5xl": "mx-auto max-w-5xl",
  "6xl": "mx-auto max-w-6xl",
  "7xl": "mx-auto max-w-7xl",
};

/**
 * Uniform page container combining `PageHeader` with a consistent vertical
 * content stack inside the Polaris light canvas.
 */
export function PageLayout({
  icon,
  title,
  subtitle,
  description,
  backLabel,
  onBack,
  badge,
  actions,
  maxWidth = "none",
  className = "",
  headerClassName = "",
  children,
}: PageLayoutProps) {
  return (
    <div
      className={`w-full space-y-4 ${MAX_WIDTH_CLASSES[maxWidth]} ${className}`.trim()}
    >
      <PageHeader
        icon={icon}
        title={title}
        subtitle={subtitle ?? description}
        backLabel={backLabel}
        onBack={onBack}
        badge={badge}
        actions={actions}
        className={`mb-0 ${headerClassName}`.trim()}
      />
      {children}
    </div>
  );
}
