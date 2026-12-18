"use client";

import { useEffect, useRef, useState } from "react";
import { usePathname } from "next/navigation";

const START_EVENT = "quants:nav-start";
const DONE_EVENT = "quants:nav-done";

/** Trigger the global top page loading bar (safe to call from any client handler). */
export function startPageLoader(): void {
  if (typeof window !== "undefined") {
    window.dispatchEvent(new Event(START_EVENT));
  }
}

/** Complete and hide the global top page loading bar. */
export function finishPageLoader(): void {
  if (typeof window !== "undefined") {
    window.dispatchEvent(new Event(DONE_EVENT));
  }
}

/**
 * Fixed top-of-viewport progress indicator for internal navigations and refreshes.
 */
export function TopLoadingBar() {
  const pathname = usePathname();
  const [visible, setVisible] = useState(false);
  const [progress, setProgress] = useState(0);

  const trickleRef = useRef<number | null>(null);
  const finishTimerRef = useRef<number | null>(null);
  const safetyTimerRef = useRef<number | null>(null);

  const clearTimers = () => {
    if (trickleRef.current !== null) {
      window.clearInterval(trickleRef.current);
      trickleRef.current = null;
    }
    if (finishTimerRef.current !== null) {
      window.clearTimeout(finishTimerRef.current);
      finishTimerRef.current = null;
    }
    if (safetyTimerRef.current !== null) {
      window.clearTimeout(safetyTimerRef.current);
      safetyTimerRef.current = null;
    }
  };

  const begin = () => {
    clearTimers();
    setVisible(true);
    setProgress(15);

    trickleRef.current = window.setInterval(() => {
      setProgress((prev) => {
        if (prev >= 90) return prev;
        const step = Math.max(1.2, (90 - prev) * 0.14);
        return Math.min(90, prev + step);
      });
    }, 180);

    // Guarantee bar never gets stuck if navigation is aborted or fails silently
    safetyTimerRef.current = window.setTimeout(() => {
      complete();
    }, 10000);
  };

  const complete = () => {
    clearTimers();
    setVisible((wasVisible) => {
      if (!wasVisible) return false;
      setProgress(100);
      finishTimerRef.current = window.setTimeout(() => {
        setVisible(false);
        setProgress(0);
      }, 220);
      return true;
    });
  };

  useEffect(() => {
    const onStart = () => begin();
    const onDone = () => complete();

    const onClick = (event: MouseEvent) => {
      if (
        event.defaultPrevented ||
        event.button !== 0 ||
        event.metaKey ||
        event.ctrlKey ||
        event.shiftKey ||
        event.altKey
      ) {
        return;
      }

      const target = event.target as HTMLElement | null;
      const anchor = target?.closest("a");
      if (!anchor) return;
      if (anchor.target && anchor.target !== "_self") return;
      if (anchor.hasAttribute("download")) return;

      const hrefAttr = anchor.getAttribute("href");
      if (!hrefAttr || hrefAttr.startsWith("#") || hrefAttr.startsWith("mailto:") || hrefAttr.startsWith("tel:")) {
        return;
      }

      let nextUrl: URL;
      try {
        nextUrl = new URL(anchor.href, window.location.href);
      } catch {
        return;
      }

      if (nextUrl.origin !== window.location.origin) return;
      if (nextUrl.pathname === window.location.pathname && nextUrl.search === window.location.search) {
        return;
      }
      begin();
    };

    window.addEventListener(START_EVENT, onStart);
    window.addEventListener(DONE_EVENT, onDone);
    document.addEventListener("click", onClick, true);

    return () => {
      clearTimers();
      window.removeEventListener(START_EVENT, onStart);
      window.removeEventListener(DONE_EVENT, onDone);
      document.removeEventListener("click", onClick, true);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    complete();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pathname]);

  return (
    <div
      aria-hidden={!visible}
      className="pointer-events-none fixed inset-x-0 top-0 z-[100] h-[3px] transition-opacity duration-200"
      style={{ opacity: visible ? 1 : 0 }}
    >
      <div
        className="h-full bg-gradient-to-r from-bull via-[#1f9d55] to-bull shadow-[0_0_8px_rgba(19,104,53,0.45)] transition-[width] duration-200 ease-out"
        style={{ width: `${progress}%` }}
      />
    </div>
  );
}
