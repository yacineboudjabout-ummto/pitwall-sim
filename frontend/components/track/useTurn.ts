"use client";

import { useRef, useState, type KeyboardEvent, type PointerEvent } from "react";

const STEP = Math.PI / 12;

/** Turning a scene by hand: drag sideways, or use the left and right arrow keys. */
export function useTurn(start: number) {
  const yawRef = useRef(start);
  const heldRef = useRef(false);
  const from = useRef(0);
  const [turned, setTurned] = useState(start);
  const turn = (by: number) => {
    yawRef.current += by;
    // Drawings follow only the reader. Scenes read `yawRef` on their own.
    setTurned(yawRef.current);
  };
  const release = () => {
    heldRef.current = false;
  };
  const degrees = Math.round((((turned * 180) / Math.PI) % 360) + 360) % 360;
  return {
    yawRef,
    heldRef,
    turned,
    /** For the element that is turned: a slider for assistive technology. */
    handle: {
      role: "slider",
      tabIndex: 0,
      "aria-valuemin": 0,
      "aria-valuemax": 359,
      "aria-valuenow": degrees,
      "aria-valuetext": `${degrees} degrees`,
      onKeyDown: (e: KeyboardEvent) => {
        const way = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
        if (!way) return;
        e.preventDefault();
        turn(way * STEP);
      },
      onPointerDown: (e: PointerEvent) => {
        heldRef.current = true;
        from.current = e.clientX;
        e.currentTarget.setPointerCapture(e.pointerId);
      },
      onPointerMove: (e: PointerEvent) => {
        if (!heldRef.current) return;
        turn((from.current - e.clientX) * 0.008);
        from.current = e.clientX;
      },
      onPointerUp: release,
      onPointerCancel: release,
    },
  } as const;
}
