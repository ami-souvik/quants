"use client";

import { useEffect, useRef, useTransition } from "react";
import { useRouter } from "next/navigation";
import { Calendar, ChevronLeft, ChevronRight } from "lucide-react";
import { finishPageLoader, startPageLoader } from "@/components/TopLoadingBar";
import { useSelectedDateContext } from "@/lib/date-state";

function shiftIsoDate(dateStr: string, deltaDays: number): string {
  const [y, m, d] = dateStr.split("-").map(Number);
  if (!y || !m || !d) return dateStr;
  const dt = new Date(Date.UTC(y, m - 1, d + deltaDays));
  return dt.toISOString().slice(0, 10);
}

function formatDateLabel(dateStr: string): string {
  const [y, m, d] = dateStr.split("-").map(Number);
  if (!y || !m || !d) return dateStr;
  const dt = new Date(Date.UTC(y, m - 1, d));
  return dt.toLocaleDateString("en-IN", {
    timeZone: "UTC",
    weekday: "short",
    day: "2-digit",
    month: "short",
    year: "numeric",
  });
}

/**
 * Previous / Next day stepper synced with global SelectedDateProvider & cookies.
 */
export function DateNavButtons() {
  const router = useRouter();
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [isPending, startTransition] = useTransition();
  const wasPendingRef = useRef(false);
  const { selectedDate, today, setSelectedDate } = useSelectedDateContext();

  useEffect(() => {
    if (wasPendingRef.current && !isPending) {
      finishPageLoader();
    }
    wasPendingRef.current = isPending;
  }, [isPending]);

  const prevDate = shiftIsoDate(selectedDate, -1);
  const nextDate = shiftIsoDate(selectedDate, 1);
  const canGoNext = nextDate <= today;

  function goTo(targetDate: string) {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(targetDate)) return;
    if (targetDate > today || targetDate === selectedDate) return;
    setSelectedDate(targetDate);
    startPageLoader();
    startTransition(() => {
      router.refresh();
    });
  }

  function openCalendar() {
    const el = inputRef.current;
    if (!el) return;
    if (typeof el.showPicker === "function") {
      try {
        el.showPicker();
      } catch {
        el.focus();
      }
    } else {
      el.focus();
    }
  }

  return (
    <div
      role="group"
      aria-label="Change run date"
      className="inline-flex min-h-[44px] items-stretch border border-black/[0.15] bg-white"
    >
      <button
        type="button"
        onClick={() => goTo(prevDate)}
        aria-label={`Previous day (${prevDate})`}
        title={`Previous day: ${prevDate}`}
        className="inline-flex w-10 cursor-pointer items-center justify-center border-r border-black/[0.1] text-[#101010] transition-colors hover:bg-[#f7f7f7] focus:outline-none focus:ring-2 focus:ring-inset focus:ring-[#101010]"
      >
        <ChevronLeft size={16} aria-hidden="true" />
      </button>

      <label
        onClick={openCalendar}
        className="relative flex cursor-pointer items-center gap-1.5 px-3 text-[12px] text-[#101010] transition-colors hover:bg-[#f7f7f7] focus-within:ring-2 focus-within:ring-inset focus-within:ring-[#101010]"
        title={`Click to pick a date (current: ${selectedDate})`}
      >
        <Calendar size={13} className="shrink-0 text-[#616161]" aria-hidden="true" />
        <span className="whitespace-nowrap font-mono font-medium">
          {formatDateLabel(selectedDate)}
        </span>
        <input
          ref={inputRef}
          type="date"
          aria-label="Pick run date"
          value={selectedDate}
          max={today}
          onChange={(e) => goTo(e.target.value)}
          className="absolute inset-0 h-full w-full cursor-pointer opacity-0"
        />
      </label>

      <button
        type="button"
        onClick={() => canGoNext && goTo(nextDate)}
        disabled={!canGoNext}
        aria-label={canGoNext ? `Next day (${nextDate})` : "Already on latest date"}
        title={canGoNext ? `Next day: ${nextDate}` : "Already on latest date"}
        className={`inline-flex w-10 items-center justify-center border-l border-black/[0.1] transition-colors focus:outline-none focus:ring-2 focus:ring-inset focus:ring-[#101010] ${
          canGoNext
            ? "cursor-pointer text-[#101010] hover:bg-[#f7f7f7]"
            : "cursor-not-allowed text-[#b0b0b0]"
        }`}
      >
        <ChevronRight size={16} aria-hidden="true" />
      </button>
    </div>
  );
}
