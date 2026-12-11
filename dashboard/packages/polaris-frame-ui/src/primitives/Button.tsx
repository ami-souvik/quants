"use client";

import React from "react";
import {
  buttonClasses,
  type ButtonSize,
  type ButtonVariant,
} from "../utils/buttonClasses";

export type { ButtonVariant, ButtonSize };

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  pill?: boolean;
  loading?: boolean;
}

export function Button({
  variant = "secondary",
  size = "md",
  pill = false,
  loading = false,
  disabled,
  className = "",
  children,
  type = "button",
  ...rest
}: ButtonProps) {
  return (
    <button
      type={type}
      className={buttonClasses({ variant, size, pill, className })}
      disabled={disabled || loading}
      {...rest}
    >
      {children}
    </button>
  );
}
