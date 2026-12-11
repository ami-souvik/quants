"use client";

import React from "react";

export interface AuthShellProps {
  brand: React.ReactNode;
  headerAction?: React.ReactNode;
  title: React.ReactNode;
  subtitle?: React.ReactNode;
  footer?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}

/**
 * Centered Polaris Dark-Frame authentication card layout shared across apps.
 */
export function AuthShell({
  brand,
  headerAction,
  title,
  subtitle,
  footer,
  children,
  className = "",
}: AuthShellProps) {
  return (
    <div className="zg-admin-frame flex min-h-screen w-full items-center justify-center bg-[#0a0a0a] [background-image:radial-gradient(360px_240px_at_14%_95%,rgba(44,114,44,0.34),transparent_74%)] p-5">
      <div
        className={`w-full max-w-[420px] rounded-[20px] bg-white p-7 text-[#101010] shadow-[0_20px_50px_rgba(0,0,0,0.45),0_0_0_1px_rgba(255,255,255,0.08)] ${className}`.trim()}
      >
        <div className="mb-5 flex items-center justify-between gap-3">
          <div className="inline-flex items-center gap-2 text-[15px] font-semibold text-[#101010]">
            {brand}
          </div>
          {headerAction ? (
            <div className="text-[12.5px] text-[#616161]">{headerAction}</div>
          ) : null}
        </div>

        <h1 className="m-0 mb-1.5 text-xl font-semibold text-[#101010]">
          {title}
        </h1>
        {subtitle ? (
          <p className="m-0 mb-5 text-[13px] text-[#616161]">{subtitle}</p>
        ) : null}

        {children}

        {footer ? (
          <div className="mt-[18px] flex items-center justify-between border-t border-black/8 pt-3.5 text-xs text-[#616161]">
            {footer}
          </div>
        ) : null}
      </div>
    </div>
  );
}
