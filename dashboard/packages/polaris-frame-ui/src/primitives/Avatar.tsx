"use client";

import React from "react";

export function Avatar({
  className = "",
  children,
  ...rest
}: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={`relative flex h-9 w-9 shrink-0 items-center justify-center overflow-hidden rounded-full border border-black/10 bg-[#f2f2f2] text-[#101010] ${className}`.trim()}
      {...rest}
    >
      {children}
    </div>
  );
}

export function AvatarImage({
  className = "",
  alt = "",
  ...rest
}: React.ImgHTMLAttributes<HTMLImageElement>) {
  return (
    <img
      alt={alt}
      className={`aspect-square h-full w-full object-cover ${className}`.trim()}
      {...rest}
    />
  );
}

export function AvatarFallback({
  className = "",
  children,
  ...rest
}: React.HTMLAttributes<HTMLSpanElement>) {
  return (
    <span
      className={`flex h-full w-full items-center justify-center rounded-full bg-[#efefef] text-[11px] font-semibold uppercase tracking-wide text-[#616161] ${className}`.trim()}
      {...rest}
    >
      {children}
    </span>
  );
}
