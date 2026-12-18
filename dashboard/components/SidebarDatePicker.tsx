"use client";

import { useEffect, useRef, useTransition } from "react";
import { useRouter } from "next/navigation";
import { finishPageLoader, startPageLoader } from "@/components/TopLoadingBar";
import { useSelectedDateContext } from "@/lib/date-state";

export function SidebarDatePicker() {
  const router = useRouter();
  const [isPending, startTransition] = useTransition();
  const wasPendingRef = useRef(false);
  const {
    selectedDate,
    today,
    hasCustomDate,
    setSelectedDate,
    resetSelectedDate,
  } = useSelectedDateContext();

  useEffect(() => {
    if (wasPendingRef.current && !isPending) {
      finishPageLoader();
    }
    wasPendingRef.current = isPending;
  }, [isPending]);

  function refreshWithLoader() {
    startPageLoader();
    startTransition(() => {
      router.refresh();
    });
  }

  function handleChange(nextDate: string) {
    setSelectedDate(nextDate);
    refreshWithLoader();
  }

  function handleReset() {
    resetSelectedDate();
    refreshWithLoader();
  }

  return (
    <div className="mb-1.5 flex flex-col gap-1 border-b border-white/10 pb-2">
      <div className="flex items-center justify-between text-[11px] text-[#9e9e9e]">
        <span>Run date</span>
        {hasCustomDate && (
          <button
            type="button"
            onClick={handleReset}
            className="cursor-pointer border-0 bg-transparent p-0 text-[10.5px] font-medium text-[#c5c5c5] underline-offset-2 hover:text-white hover:underline"
          >
            Latest
          </button>
        )}
      </div>
      <input
        type="date"
        aria-label="Global run date"
        value={selectedDate}
        max={today}
        onChange={(e) => handleChange(e.target.value)}
        className="w-full rounded-lg border border-white/15 bg-[#0f0f0f] px-2 py-1 font-mono text-[12px] text-white outline-none [color-scheme:dark] focus:border-white/35"
      />
    </div>
  );
}
