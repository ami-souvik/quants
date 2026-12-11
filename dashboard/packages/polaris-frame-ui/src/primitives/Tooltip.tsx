"use client";

import React from "react";

export function TooltipProvider({ children }: { children: React.ReactNode; delayDuration?: number }) {
  return <>{children}</>;
}

export function Tooltip({ children }: { children: React.ReactNode }) {
  return <span className="group relative inline-flex">{children}</span>;
}

export function TooltipTrigger({
  children,
}: {
  asChild?: boolean;
  children: React.ReactNode;
}) {
  return <>{children}</>;
}

export function TooltipContent({
  className = "",
  children,
}: {
  className?: string;
  sideOffset?: number;
  children: React.ReactNode;
}) {
  return (
    <span
      role="tooltip"
      className={`pointer-events-none invisible absolute bottom-full left-1/2 z-50 mb-1.5 -translate-x-1/2 whitespace-nowrap rounded-lg bg-[#1a1a1a] px-2.5 py-1 text-[11px] font-medium text-white opacity-0 shadow-md transition-opacity group-hover:visible group-hover:opacity-100 ${className}`.trim()}
    >
      {children}
    </span>
  );
}
