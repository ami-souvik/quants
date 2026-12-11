export type ButtonVariant =
  | "primary"
  | "secondary"
  | "subtle"
  | "ghost"
  | "danger"
  | "danger-soft";

export type ButtonSize = "sm" | "md";

const VARIANT_CLASSES: Record<ButtonVariant, string> = {
  primary:
    "bg-[#1a1a1a] text-white border-transparent hover:bg-[#303030]",
  secondary:
    "bg-white text-[#101010] border-black/15 shadow-[0_1px_0_rgba(0,0,0,0.04)] hover:bg-[#f7f7f7]",
  subtle:
    "bg-[#f2f2f2] text-[#101010] border-transparent hover:bg-[#e5e5e5]",
  ghost:
    "bg-transparent text-[#616161] border-transparent hover:bg-[#f2f2f2] hover:text-[#101010]",
  danger:
    "bg-[#b91c1c] text-white border-transparent hover:bg-[#991b1b]",
  "danger-soft":
    "bg-[#fee2e2] text-[#b91c1c] border-transparent hover:bg-[#fecaca]",
};

const SIZE_CLASSES: Record<ButtonSize, string> = {
  sm: "h-7 px-2.5 text-xs",
  md: "h-8 px-3.5 text-[13px]",
};

export interface ButtonClassesOptions {
  variant?: ButtonVariant;
  size?: ButtonSize;
  pill?: boolean;
  className?: string;
}

/**
 * Returns Polaris button Tailwind classes for both `<Button>` and `<Link>` elements.
 */
export function buttonClasses({
  variant = "secondary",
  size = "md",
  pill = false,
  className = "",
}: ButtonClassesOptions = {}): string {
  return [
    "inline-flex items-center justify-center gap-1.5 font-medium border cursor-pointer no-underline transition-colors duration-150 disabled:opacity-55 disabled:cursor-not-allowed",
    pill ? "rounded-full" : "rounded-lg",
    VARIANT_CLASSES[variant],
    SIZE_CLASSES[size],
    className,
  ]
    .filter(Boolean)
    .join(" ");
}
