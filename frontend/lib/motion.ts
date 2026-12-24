"use client";

import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";
import { MOTION } from "./theme";

const QUERY = "(prefers-reduced-motion: reduce)";
const listen = (change: () => void) => {
  const media = window.matchMedia(QUERY);
  media.addEventListener("change", change);
  return () => media.removeEventListener("change", change);
};

/** Whether the reader asked for less motion. Scripts and scenes must respect it, as the CSS does. */
export const useStill = () =>
  useSyncExternalStore(
    listen,
    () => window.matchMedia(QUERY).matches,
    () => true,
  );

let webgl: boolean | undefined;
function hasWebgl(): boolean {
  if (webgl === undefined) {
    const context = document.createElement("canvas").getContext("webgl2");
    webgl = context !== null;
    context?.getExtension("WEBGL_lose_context")?.loseContext();
  }
  return webgl;
}
const never = () => () => {};
/** False until the page runs in a browser that can draw 3D. */
export const useWebgl = () =>
  useSyncExternalStore(never, hasWebgl, () => false);

/** Whether an element is near the screen, so that scenes can rest while it is not. */
export function useOnScreen(ref: React.RefObject<Element | null>) {
  const [seen, setSeen] = useState(false);
  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    const observer = new IntersectionObserver(([entry]) =>
      setSeen(entry?.isIntersecting ?? false),
    );
    observer.observe(element);
    return () => observer.disconnect();
  }, [ref]);
  return seen;
}

const smooth = (t: number) => (t < 0.5 ? 4 * t ** 3 : 1 - (2 - 2 * t) ** 3 / 2);

/** Numbers that move to their new values instead of jumping. */
export function useTween(target: readonly number[], duration = MOTION.move) {
  const still = useStill();
  const [shown, setShown] = useState<readonly number[]>(target);
  const current = useRef<readonly number[]>(target);
  const key = target.join();
  useEffect(() => {
    const goal = key.split(",").map(Number);
    const from = current.current;
    let frame = 0;
    const start = performance.now();
    const step = (now: number) => {
      const t =
        still || from.length !== goal.length
          ? 1
          : Math.min(1, (now - start) / duration);
      const next = goal.map((g, i) =>
        t === 1 ? g : from[i]! + (g - from[i]!) * smooth(t),
      );
      current.current = next;
      setShown(next);
      if (t < 1) frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [key, still, duration]);
  return shown;
}

/**
 * Rows that glide to a new place when their order changes. Give each row its key and its height on
 * the page, and call the result as its ref.
 */
export function useGlide(tops: Map<string, number>) {
  const still = useStill();
  const nodes = useRef(new Map<string, SVGGElement>());
  const before = useRef(new Map<string, number>());
  useLayoutEffect(() => {
    if (!still)
      for (const [key, top] of tops) {
        const old = before.current.get(key);
        if (old === undefined || old === top) continue;
        nodes.current
          .get(key)
          ?.animate(
            [
              { transform: `translate(0, ${old}px)` },
              { transform: `translate(0, ${top}px)` },
            ],
            { duration: MOTION.move, easing: "cubic-bezier(0.65, 0, 0.35, 1)" },
          );
      }
    before.current = new Map(tops);
  }, [tops, still]);
  return useCallback(
    (key: string) => (node: SVGGElement | null) => {
      if (node) nodes.current.set(key, node);
      else nodes.current.delete(key);
    },
    [],
  );
}

/** Keeps the chosen entry of a sideways list on screen, without moving the page. */
export function useInView<T extends HTMLElement>(chosen: string) {
  const list = useRef<T>(null);
  const still = useStill();
  useEffect(() => {
    const box = list.current;
    const own = box?.querySelector<HTMLElement>("[data-chosen=true]");
    if (!box || !own) return;
    const [outer, inner] = [
      box.getBoundingClientRect(),
      own.getBoundingClientRect(),
    ];
    if (inner.left >= outer.left && inner.right <= outer.right) return;
    box.scrollBy({
      left: inner.left - outer.left - (outer.width - inner.width) / 2,
      behavior: still ? "instant" : "smooth",
    });
  }, [chosen, still]);
  return list;
}
