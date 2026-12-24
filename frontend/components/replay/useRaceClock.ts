"use client";

import { useCallback, useEffect, useRef, useState } from "react";

/** How often the numbers around the scene are refreshed, in milliseconds. */
const REFRESH = 100;

/**
 * Race time that runs while playing. The scene reads `clockRef` on every frame, the page gets a copy
 * ten times a second. `limit` stops the clock, for as long as the engine still thinks.
 */
export function useRaceClock(
  begin: number,
  { playing, speed, limit }: { playing: boolean; speed: number; limit: number },
) {
  const clockRef = useRef(begin);
  const [shown, setShown] = useState(begin);
  const seek = useCallback((to: number) => {
    clockRef.current = to;
    setShown(to);
  }, []);
  useEffect(() => {
    if (!playing) return;
    let [last, told] = [performance.now(), 0];
    let frame = requestAnimationFrame(function tick(now) {
      // After a pause of the browser, go on from where it was.
      const passed = Math.min(now - last, 100) / 1000;
      last = now;
      clockRef.current = Math.max(
        clockRef.current,
        Math.min(limit, clockRef.current + passed * speed),
      );
      if (now - told >= REFRESH) {
        told = now;
        setShown(clockRef.current);
      }
      frame = requestAnimationFrame(tick);
    });
    return () => {
      cancelAnimationFrame(frame);
      setShown(clockRef.current);
    };
  }, [playing, speed, limit]);
  return { clockRef, shown, seek };
}
