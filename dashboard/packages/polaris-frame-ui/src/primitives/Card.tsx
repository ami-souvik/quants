"use client";

import React from "react";

export interface CardProps
  extends Omit<React.HTMLAttributes<HTMLElement>, "title"> {
  title?: React.ReactNode;
  subtitle?: React.ReactNode;
  actions?: React.ReactNode;
  padded?: boolean;
  muted?: boolean;
  asChild?: boolean;
  className?: string;
  children: React.ReactNode;
}

export function Card({
  title,
  subtitle,
  actions,
  padded = true,
  muted = false,
  asChild = false,
  className = "",
  children,
  ...rest
}: CardProps) {
  void asChild;
  return (
    <section
      className={[
        "rounded-xl shadow-[0_9px_10px_-8px_rgba(0,0,0,0.13),0_-2px_4px_rgba(255,255,255,0.5),0_2px_1px_-1px_rgba(0,0,0,0.05),0_0_0_1px_rgba(0,0,0,0.07)]",
        muted ? "bg-[#f7f7f7]" : "bg-white",
        padded ? "p-4" : "",
        className,
      ]
        .filter(Boolean)
        .join(" ")}
      {...rest}
    >
      {title || actions || subtitle ? (
        <header className="mb-3 flex items-start justify-between gap-3">
          <div>
            {title ? (
              <h2 className="m-0 text-sm font-semibold text-[#101010]">
                {title}
              </h2>
            ) : null}
            {subtitle ? (
              <p className="m-0 mt-0.5 text-xs text-[#616161]">{subtitle}</p>
            ) : null}
          </div>
          {actions ? (
            <div className="flex items-center gap-2">{actions}</div>
          ) : null}
        </header>
      ) : null}
      {children}
    </section>
  );
}

export function CardHeader({
  className = "",
  children,
  ...rest
}: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={`flex flex-row items-center justify-between border-b border-black/8 px-5 py-3.5 ${className}`.trim()}
      {...rest}
    >
      {children}
    </div>
  );
}

export function CardTitle({
  className = "",
  children,
  ...rest
}: React.HTMLAttributes<HTMLHeadingElement>) {
  return (
    <h3
      className={`m-0 text-sm font-semibold leading-5 text-[#101010] ${className}`.trim()}
      {...rest}
    >
      {children}
    </h3>
  );
}

export function CardDescription({
  className = "",
  children,
  ...rest
}: React.HTMLAttributes<HTMLParagraphElement>) {
  return (
    <p
      className={`m-0 mt-0.5 text-xs text-[#616161] ${className}`.trim()}
      {...rest}
    >
      {children}
    </p>
  );
}

export function CardContent({
  className = "",
  children,
  ...rest
}: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div className={`px-5 py-4 ${className}`.trim()} {...rest}>
      {children}
    </div>
  );
}

export function CardSection({
  title,
  className = "",
  children,
}: {
  title?: React.ReactNode;
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <div
      className={`[&+&]:mt-3.5 [&+&]:border-t [&+&]:border-black/8 [&+&]:pt-3.5 ${className}`.trim()}
    >
      {title ? (
        <h3 className="m-0 mb-2 text-[13px] font-semibold text-[#101010]">
          {title}
        </h3>
      ) : null}
      {children}
    </div>
  );
}

export function Section({
  children,
  className = "",
  ...rest
}: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <section
      className={`overflow-hidden rounded-xl bg-white shadow-[0_9px_10px_-8px_rgba(0,0,0,0.13),0_-2px_4px_rgba(255,255,255,0.5),0_2px_1px_-1px_rgba(0,0,0,0.05),0_0_0_1px_rgba(0,0,0,0.07)] ${className}`.trim()}
      {...rest}
    >
      {children}
    </section>
  );
}

export interface SectionHeaderProps {
  icon?: React.ReactNode;
  title: React.ReactNode;
  description?: React.ReactNode;
  actions?: React.ReactNode;
  className?: string;
}

export function SectionHeader({
  icon,
  title,
  description,
  actions,
  className = "",
}: SectionHeaderProps) {
  return (
    <div
      className={`flex flex-wrap items-center justify-between gap-3 border-b border-black/8 bg-[#fafafa] px-4 py-3 ${className}`.trim()}
    >
      <div className="flex items-center gap-2.5">
        {icon ? (
          <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-black/8 bg-white text-[#616161]">
            {icon}
          </div>
        ) : null}
        <div>
          {typeof title === "string" ? (
            <h3 className="m-0 text-[13.5px] font-semibold text-[#101010]">
              {title}
            </h3>
          ) : (
            title
          )}
          {description ? (
            <p className="m-0 mt-0.5 text-[11.5px] text-[#616161]">
              {description}
            </p>
          ) : null}
        </div>
      </div>
      {actions ? (
        <div className="flex shrink-0 items-center gap-2">{actions}</div>
      ) : null}
    </div>
  );
}

export function SectionContent({
  children,
  className = "",
  ...rest
}: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div className={`px-4 py-4 ${className}`.trim()} {...rest}>
      {children}
    </div>
  );
}

export interface KpiGridProps extends React.HTMLAttributes<HTMLDivElement> {
  columns?: 2 | 3 | 4;
}

const KPI_GRID_COLS: Record<NonNullable<KpiGridProps["columns"]>, string> = {
  2: "grid-cols-1 sm:grid-cols-2",
  3: "grid-cols-1 sm:grid-cols-2 lg:grid-cols-3",
  4: "grid-cols-1 sm:grid-cols-2 lg:grid-cols-4",
};

export function KpiGrid({
  columns = 4,
  className = "",
  children,
  ...rest
}: KpiGridProps) {
  return (
    <div
      className={`grid gap-3.5 ${KPI_GRID_COLS[columns]} ${className}`.trim()}
      {...rest}
    >
      {children}
    </div>
  );
}

export interface KpiCardProps {
  label: React.ReactNode;
  value: React.ReactNode;
  delta?: React.ReactNode;
  deltaTone?: "neutral" | "positive" | "negative";
  icon?: React.ReactNode;
  onClick?: () => void;
  className?: string;
}

const DELTA_TONE_CLASSES: Record<
  NonNullable<KpiCardProps["deltaTone"]>,
  string
> = {
  neutral: "text-[#616161]",
  positive: "text-[#136835]",
  negative: "text-[#b91c1c]",
};

export function KpiCard({
  label,
  value,
  delta,
  deltaTone = "neutral",
  icon,
  onClick,
  className = "",
}: KpiCardProps) {
  return (
    <Card
      onClick={onClick}
      className={`flex flex-col gap-1.5 ${
        onClick
          ? "cursor-pointer transition-shadow hover:shadow-[0_12px_20px_-10px_rgba(0,0,0,0.16),0_0_0_1px_rgba(0,0,0,0.09)]"
          : ""
      } ${className}`.trim()}
    >
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-medium text-[#616161]">{label}</span>
        {icon ? <span className="text-[#616161]">{icon}</span> : null}
      </div>
      <div className="text-[22px] font-semibold leading-7 tracking-[-0.02em] text-[#101010] tabular-nums">
        {value}
      </div>
      {delta ? (
        <span className={`text-xs font-medium ${DELTA_TONE_CLASSES[deltaTone]}`}>
          {delta}
        </span>
      ) : null}
    </Card>
  );
}
