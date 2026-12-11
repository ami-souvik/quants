"use client";

import React from "react";

export type LabelProps = React.LabelHTMLAttributes<HTMLLabelElement>;

export function Label({ className = "", children, ...rest }: LabelProps) {
  return (
    <label
      className={`inline-flex items-center gap-1.5 text-[13px] font-medium text-[#101010] select-none ${className}`.trim()}
      {...rest}
    >
      {children}
    </label>
  );
}

export interface FieldProps {
  label?: React.ReactNode;
  htmlFor?: string;
  hint?: React.ReactNode;
  error?: React.ReactNode;
  required?: boolean;
  className?: string;
  children: React.ReactNode;
}

export function Field({
  label,
  htmlFor,
  hint,
  error,
  required = false,
  className = "",
  children,
}: FieldProps) {
  return (
    <div className={`flex flex-col gap-1.5 ${className}`.trim()}>
      {label ? (
        <label
          className="text-[13px] font-medium text-[#101010]"
          htmlFor={htmlFor}
        >
          {label}
          {required ? <span className="text-[#b91c1c]"> *</span> : null}
        </label>
      ) : null}
      {children}
      {error ? (
        <p className="m-0 text-xs text-[#b91c1c]" role="alert">
          {error}
        </p>
      ) : hint ? (
        <p className="m-0 text-xs text-[#616161]">{hint}</p>
      ) : null}
    </div>
  );
}

const BASE_CONTROL_CLS =
  "w-full rounded-lg border bg-white text-[13px] leading-5 text-[#101010] placeholder:text-[#8a8a8a] outline-none transition-[border-color,box-shadow] duration-150 focus:border-[#005bd3] focus:shadow-[0_0_0_2px_rgba(0,91,211,0.16)] disabled:cursor-not-allowed disabled:bg-[#f7f7f7] disabled:opacity-60";

export interface InputProps
  extends Omit<React.InputHTMLAttributes<HTMLInputElement>, "prefix"> {
  prefix?: React.ReactNode;
  suffix?: React.ReactNode;
  hasError?: boolean;
}

export const Input = React.forwardRef<HTMLInputElement, InputProps>(
  function Input(
    { prefix, suffix, hasError = false, className = "", ...rest },
    ref
  ) {
    const borderCls = hasError ? "border-[#b91c1c]" : "border-black/15";

    if (prefix || suffix) {
      return (
        <div
          className={`flex items-center overflow-hidden rounded-lg border bg-white transition-[border-color,box-shadow] duration-150 focus-within:border-[#005bd3] focus-within:shadow-[0_0_0_2px_rgba(0,91,211,0.16)] ${borderCls} ${className}`.trim()}
        >
          {prefix ? (
            <span className="px-2.5 text-xs text-[#616161] select-none">
              {prefix}
            </span>
          ) : null}
          <input
            ref={ref}
            className="h-[34px] min-w-0 flex-1 border-0 bg-transparent px-2.5 text-[13px] leading-5 text-[#101010] placeholder:text-[#8a8a8a] outline-none"
            {...rest}
          />
          {suffix ? (
            <span className="px-2.5 text-xs text-[#616161] select-none">
              {suffix}
            </span>
          ) : null}
        </div>
      );
    }

    return (
      <input
        ref={ref}
        className={`${BASE_CONTROL_CLS} h-[34px] px-2.5 ${borderCls} ${className}`.trim()}
        {...rest}
      />
    );
  }
);

export interface TextareaProps
  extends React.TextareaHTMLAttributes<HTMLTextAreaElement> {
  hasError?: boolean;
}

export const Textarea = React.forwardRef<HTMLTextAreaElement, TextareaProps>(
  function Textarea({ hasError = false, className = "", ...rest }, ref) {
    const borderCls = hasError ? "border-[#b91c1c]" : "border-black/15";
    return (
      <textarea
        ref={ref}
        className={`${BASE_CONTROL_CLS} resize-y px-2.5 py-2 ${borderCls} ${className}`.trim()}
        {...rest}
      />
    );
  }
);

export interface SelectProps
  extends React.SelectHTMLAttributes<HTMLSelectElement> {
  hasError?: boolean;
}

export const Select = React.forwardRef<HTMLSelectElement, SelectProps>(
  function Select(
    { hasError = false, className = "", children, ...rest },
    ref
  ) {
    const borderCls = hasError ? "border-[#b91c1c]" : "border-black/15";
    return (
      <select
        ref={ref}
        className={`${BASE_CONTROL_CLS} h-[34px] px-2.5 ${borderCls} ${className}`.trim()}
        {...rest}
      >
        {children}
      </select>
    );
  }
);

export interface CheckboxProps
  extends Omit<React.InputHTMLAttributes<HTMLInputElement>, "type"> {
  label?: React.ReactNode;
}

export const Checkbox = React.forwardRef<HTMLInputElement, CheckboxProps>(
  function Checkbox({ label, className = "", id, ...rest }, ref) {
    return (
      <label
        className={`inline-flex cursor-pointer items-center gap-2 ${className}`.trim()}
        htmlFor={id}
      >
        <input
          ref={ref}
          id={id}
          type="checkbox"
          className="h-[15px] w-[15px] cursor-pointer accent-[#1a1a1a]"
          {...rest}
        />
        {label ? (
          <span className="text-[13px] text-[#101010]">{label}</span>
        ) : null}
      </label>
    );
  }
);

export interface SwitchProps {
  checked: boolean;
  onCheckedChange?: (checked: boolean) => void;
  disabled?: boolean;
  ariaLabel?: string;
  className?: string;
}

export function Switch({
  checked,
  onCheckedChange,
  disabled = false,
  ariaLabel,
  className = "",
}: SwitchProps) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={ariaLabel}
      disabled={disabled}
      onClick={() => onCheckedChange?.(!checked)}
      className={`relative inline-flex h-5 w-[34px] shrink-0 cursor-pointer items-center rounded-full border-0 p-0.5 transition-colors duration-150 disabled:cursor-not-allowed disabled:opacity-50 ${
        checked ? "bg-[#1a1a1a]" : "bg-[#d1d5db]"
      } ${className}`.trim()}
    >
      <span
        className={`block h-4 w-4 rounded-full bg-white shadow-sm transition-transform duration-150 ${
          checked ? "translate-x-[14px]" : "translate-x-0"
        }`}
      />
    </button>
  );
}
