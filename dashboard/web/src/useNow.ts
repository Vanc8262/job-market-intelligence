import { useEffect, useState } from "react";

const HOUR = 3_600_000;

/**
 * The time, read again every hour and when the tab is shown or hidden, so a page left open
 * turns amber once its snapshot is old. A browser may not run timers in a hidden tab.
 */
export function useNow(): Date {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const read = () => setNow(new Date());
    const timer = setInterval(read, HOUR);
    document.addEventListener("visibilitychange", read);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", read);
    };
  }, []);
  return now;
}
