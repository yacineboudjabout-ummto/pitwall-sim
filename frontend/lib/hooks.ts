"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, follow, type Job, type Problem } from "./api";

export type Loaded<T> =
  | { state: "loading"; job?: Job }
  | { state: "error"; problem: Problem }
  | { state: "ready"; data: T };

const asProblem = (error: unknown): Problem =>
  error instanceof ApiError
    ? error.problem
    : { error: "Something went wrong.", next_step: "Reload the page." };

/** Load once per key. A null key waits. */
export function useLoad<T>(
  key: string | null,
  load: () => Promise<T>,
): Loaded<T> & { retry: () => void } {
  const [attempt, setAttempt] = useState(0);
  const [found, setFound] = useState<{ key: string; value: Loaded<T> }>();
  const latest = useRef(load);
  useEffect(() => {
    latest.current = load;
  });
  const full = key === null ? null : `${key}#${attempt}`;
  useEffect(() => {
    if (full === null) return;
    let current = true;
    latest.current().then(
      (data) =>
        current && setFound({ key: full, value: { state: "ready", data } }),
      (error: unknown) =>
        current &&
        setFound({
          key: full,
          value: { state: "error", problem: asProblem(error) },
        }),
    );
    return () => {
      current = false;
    };
  }, [full]);
  const value: Loaded<T> =
    found && found.key === full ? found.value : { state: "loading" };
  return { ...value, retry: useCallback(() => setAttempt((n) => n + 1), []) };
}

/** Run a server job per key and follow its progress. A null key waits. */
export function useJob<T>(
  key: string | null,
  start: () => Promise<Job>,
): Loaded<T> & { retry: () => void } {
  const [attempt, setAttempt] = useState(0);
  const [found, setFound] = useState<{ key: string; value: Loaded<T> }>();
  const latest = useRef(start);
  useEffect(() => {
    latest.current = start;
  });
  const full = key === null ? null : `${key}#${attempt}`;
  useEffect(() => {
    if (full === null) return;
    const abort = new AbortController();
    const set = (value: Loaded<T>) => {
      if (!abort.signal.aborted) setFound({ key: full, value });
    };
    latest
      .current()
      .then((job) =>
        follow<T>(
          job,
          (now) => set({ state: "loading", job: now }),
          abort.signal,
        ),
      )
      .then(
        (data) => set({ state: "ready", data }),
        (error: unknown) => set({ state: "error", problem: asProblem(error) }),
      );
    return () => abort.abort();
  }, [full]);
  const value: Loaded<T> =
    found && found.key === full ? found.value : { state: "loading" };
  return { ...value, retry: useCallback(() => setAttempt((n) => n + 1), []) };
}

/** Width of an element, updated when it changes. */
export function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    const observer = new ResizeObserver(([entry]) => {
      if (entry) setWidth(Math.floor(entry.contentRect.width));
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  return [ref, width] as const;
}
