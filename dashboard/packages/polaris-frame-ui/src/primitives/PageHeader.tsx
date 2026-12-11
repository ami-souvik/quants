"use client";

import React from "react";
import { Badge, type BadgeTone } from "./Badge";

export interface PageHeaderProps {
  icon?: React.ReactNode;
  title: React.ReactNode;
  backLabel?: string;
  onBack?: () => void;
  badge?: { label: string; tone?: BadgeTone };
  subtitle?: React.ReactNode;
  actions?: React.ReactNode;
  className?: string;
}

export function PageHeader({
  icon,
  title,
  backLabel = "Back",
  onBack,
  badge,
  subtitle,
  actions,
  className = "",
}: PageHeaderProps) {
  return (
    <header
      className={`mb-4 flex flex-wrap items-center justify-between gap-3 ${className}`.trim()}
    >
      <div className="flex items-center gap-2.5">
        {onBack ? (
          <button
            type="button"
            className="inline-flex h-[30px] w-[30px] cursor-pointer items-center justify-center rounded-lg border border-black/15 bg-white text-[#101010] hover:bg-[#f7f7f7]"
            onClick={onBack}
            aria-label={backLabel}
          >
            ←
          </button>
        ) : null}
        <div>
          <div className="flex items-center gap-2">
            {icon ? (
              <span className="inline-flex shrink-0 items-center text-[#303030]">
                {icon}
              </span>
            ) : null}
            <h1 className="m-0 text-lg font-semibold text-[#101010]">
              {title}
            </h1>
            {badge ? (
              <Badge tone={badge.tone ?? "neutral"}>{badge.label}</Badge>
            ) : null}
          </div>
          {subtitle ? (
            <p className="m-0 mt-0.5 text-xs text-[#616161]">{subtitle}</p>
          ) : null}
        </div>
      </div>
      {actions ? (
        <div className="flex flex-wrap items-center gap-2">{actions}</div>
      ) : null}
    </header>
  );
}
