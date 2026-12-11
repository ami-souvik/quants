"use client";

import React, { createContext, useContext, useEffect, useState } from "react";
import { Button } from "./Button";

export interface ModalProps {
  open: boolean;
  title?: React.ReactNode;
  ariaLabel?: string;
  maxWidth?: number;
  onClose: () => void;
  footer?: React.ReactNode;
  children: React.ReactNode;
}

export function Modal({
  open,
  title,
  ariaLabel,
  maxWidth = 480,
  onClose,
  footer,
  children,
}: ModalProps) {
  useEffect(() => {
    if (!open) return;
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4"
      role="dialog"
      aria-modal="true"
      aria-label={ariaLabel ?? (typeof title === "string" ? title : "Dialog")}
      onClick={onClose}
    >
      <div
        className="w-full rounded-2xl bg-white p-5 text-[#101010] shadow-[0_20px_48px_rgba(0,0,0,0.22),0_0_0_1px_rgba(0,0,0,0.08)]"
        style={{ maxWidth: `${maxWidth}px` }}
        onClick={(e) => e.stopPropagation()}
      >
        {title ? (
          <h2 className="m-0 mb-2 text-base font-semibold text-[#101010]">
            {title}
          </h2>
        ) : null}
        <div>{children}</div>
        {footer ? (
          <div className="mt-4 flex justify-end gap-2">{footer}</div>
        ) : null}
      </div>
    </div>
  );
}

export interface DeleteConfirmModalProps {
  open: boolean;
  itemName: string;
  title?: string;
  description?: React.ReactNode;
  confirmLabel?: string;
  deletingLabel?: string;
  onCancel: () => void;
  onConfirm: () => void;
  isDeleting?: boolean;
}

export function DeleteConfirmModal({
  open,
  itemName,
  title,
  description,
  confirmLabel = "Delete product",
  deletingLabel = "Deleting...",
  onCancel,
  onConfirm,
  isDeleting = false,
}: DeleteConfirmModalProps) {
  return (
    <Modal
      open={open}
      onClose={onCancel}
      maxWidth={420}
      ariaLabel={`Delete ${itemName}`}
      title={title ?? `Delete ${itemName}?`}
      footer={
        <>
          <Button variant="secondary" onClick={onCancel} disabled={isDeleting}>
            Cancel
          </Button>
          <Button variant="danger" onClick={onConfirm} disabled={isDeleting}>
            {isDeleting ? deletingLabel : confirmLabel}
          </Button>
        </>
      }
    >
      <p className="m-0 mb-4 text-[13px] leading-[19px] text-[#616161]">
        {description ?? (
          <>
            This will permanently remove <strong>{itemName}</strong> from your
            storefront and collections. This action cannot be undone.
          </>
        )}
      </p>
    </Modal>
  );
}

interface DialogContextValue {
  open: boolean;
  setOpen: (next: boolean) => void;
}

const DialogContext = createContext<DialogContextValue | null>(null);

function useDialogContext() {
  const ctx = useContext(DialogContext);
  if (!ctx) {
    throw new Error("Dialog subcomponents must be used within <Dialog>.");
  }
  return ctx;
}

export interface DialogProps {
  open?: boolean;
  defaultOpen?: boolean;
  onOpenChange?: (open: boolean) => void;
  children: React.ReactNode;
}

export function Dialog({
  open: controlledOpen,
  defaultOpen = false,
  onOpenChange,
  children,
}: DialogProps) {
  const [uncontrolledOpen, setUncontrolledOpen] = useState(defaultOpen);
  const open = controlledOpen !== undefined ? controlledOpen : uncontrolledOpen;

  function setOpen(next: boolean) {
    if (controlledOpen === undefined) {
      setUncontrolledOpen(next);
    }
    onOpenChange?.(next);
  }

  return (
    <DialogContext.Provider value={{ open, setOpen }}>
      {children}
    </DialogContext.Provider>
  );
}

export interface DialogTriggerProps {
  asChild?: boolean;
  children: React.ReactNode;
}

export function DialogTrigger({
  asChild = false,
  children,
}: DialogTriggerProps) {
  const { setOpen } = useDialogContext();

  if (asChild && React.isValidElement<{ onClick?: React.MouseEventHandler }>(children)) {
    return React.cloneElement(children, {
      onClick: (e: React.MouseEvent) => {
        children.props.onClick?.(e);
        setOpen(true);
      },
    });
  }

  return (
    <button type="button" onClick={() => setOpen(true)}>
      {children}
    </button>
  );
}

export interface DialogContentProps
  extends React.HTMLAttributes<HTMLDivElement> {
  children: React.ReactNode;
}

export function DialogContent({
  className = "",
  children,
  ...rest
}: DialogContentProps) {
  const { open, setOpen } = useDialogContext();

  useEffect(() => {
    if (!open) return;
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") setOpen(false);
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, setOpen]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4"
      role="dialog"
      aria-modal="true"
      onClick={() => setOpen(false)}
    >
      <div
        className={`relative max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-2xl bg-white p-6 text-[#101010] shadow-[0_20px_48px_rgba(0,0,0,0.22),0_0_0_1px_rgba(0,0,0,0.08)] ${className}`.trim()}
        onClick={(e) => e.stopPropagation()}
        {...rest}
      >
        <button
          type="button"
          onClick={() => setOpen(false)}
          aria-label="Close"
          className="absolute top-4 right-4 inline-flex h-7 w-7 cursor-pointer items-center justify-center rounded-lg border-0 bg-[#f2f2f2] text-sm font-medium text-[#616161] transition-colors hover:bg-[#e5e5e5] hover:text-[#101010]"
        >
          ×
        </button>
        <div className="flex flex-col gap-4">{children}</div>
      </div>
    </div>
  );
}

export function DialogHeader({
  className = "",
  children,
  ...rest
}: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={`flex flex-col gap-1 pr-8 text-left ${className}`.trim()}
      {...rest}
    >
      {children}
    </div>
  );
}

export function DialogFooter({
  className = "",
  children,
  ...rest
}: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={`flex flex-col-reverse gap-2 pt-2 sm:flex-row sm:justify-end ${className}`.trim()}
      {...rest}
    >
      {children}
    </div>
  );
}

export function DialogTitle({
  className = "",
  children,
  ...rest
}: React.HTMLAttributes<HTMLHeadingElement>) {
  return (
    <h2
      className={`m-0 text-base font-semibold leading-6 text-[#101010] ${className}`.trim()}
      {...rest}
    >
      {children}
    </h2>
  );
}

export function DialogDescription({
  className = "",
  children,
  ...rest
}: React.HTMLAttributes<HTMLParagraphElement>) {
  return (
    <p
      className={`m-0 text-xs leading-5 text-[#616161] ${className}`.trim()}
      {...rest}
    >
      {children}
    </p>
  );
}
