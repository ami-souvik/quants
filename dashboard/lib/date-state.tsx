"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
} from "react";

export const DATE_COOKIE_NAME = "quants_selected_date";
const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;

export function getTodayIstDate(): string {
  return new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
}

export function readDateCookie(): string | null {
  if (typeof document === "undefined") return null;
  const match = document.cookie
    .split("; ")
    .find((row) => row.startsWith(`${DATE_COOKIE_NAME}=`));
  if (!match) return null;
  const val = decodeURIComponent(match.split("=")[1] ?? "");
  return DATE_RE.test(val) ? val : null;
}

export function writeDateCookie(dateStr: string): void {
  if (typeof document === "undefined" || !DATE_RE.test(dateStr)) return;
  document.cookie = `${DATE_COOKIE_NAME}=${encodeURIComponent(dateStr)}; path=/; max-age=2592000; samesite=lax`;
}

export function clearDateCookie(): void {
  if (typeof document === "undefined") return;
  document.cookie = `${DATE_COOKIE_NAME}=; path=/; max-age=0; samesite=lax`;
}

interface SelectedDateContextValue {
  selectedDate: string;
  today: string;
  hasCustomDate: boolean;
  setSelectedDate: (nextDate: string) => void;
  resetSelectedDate: () => void;
}

const SelectedDateContext = createContext<SelectedDateContextValue | null>(null);

/**
 * Provides the global selected run date backed by React Context and cookies.
 */
export function SelectedDateProvider({
  children,
}: {
  children: React.ReactNode;
}) {
  const [today, setToday] = useState<string>(() => getTodayIstDate());
  const [selectedDate, setSelectedDateState] = useState<string>(() =>
    getTodayIstDate(),
  );
  const [hasCustomDate, setHasCustomDate] = useState(false);

  useEffect(() => {
    const istToday = getTodayIstDate();
    setToday(istToday);
    const saved = readDateCookie();
    if (saved) {
      setSelectedDateState(saved);
      setHasCustomDate(true);
    } else {
      setSelectedDateState(istToday);
      setHasCustomDate(false);
    }
  }, []);

  const setSelectedDate = useCallback((nextDate: string) => {
    if (!DATE_RE.test(nextDate)) return;
    writeDateCookie(nextDate);
    setSelectedDateState(nextDate);
    setHasCustomDate(true);
  }, []);

  const resetSelectedDate = useCallback(() => {
    clearDateCookie();
    const istToday = getTodayIstDate();
    setToday(istToday);
    setSelectedDateState(istToday);
    setHasCustomDate(false);
  }, []);

  return (
    <SelectedDateContext.Provider
      value={{
        selectedDate,
        today,
        hasCustomDate,
        setSelectedDate,
        resetSelectedDate,
      }}
    >
      {children}
    </SelectedDateContext.Provider>
  );
}

/**
 * Access the global selected date state and setters from React Context.
 */
export function useSelectedDateContext(): SelectedDateContextValue {
  const ctx = useContext(SelectedDateContext);
  if (!ctx) {
    throw new Error("useSelectedDateContext must be used inside SelectedDateProvider");
  }
  return ctx;
}

/**
 * Return the active YYYY-MM-DD run date from React Context.
 */
export function useSelectedDate(): string {
  return useSelectedDateContext().selectedDate;
}
