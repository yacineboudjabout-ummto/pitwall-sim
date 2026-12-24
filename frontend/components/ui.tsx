"use client";

import type { ReactNode } from "react";
import type { AnyCompound, Job, Problem } from "@/lib/api";
import { COMPOUNDS, ON_COMPOUND } from "@/lib/format";

/** A tyre, always with its letter: colour is never the only signal. */
export function Tyre({
  compound,
  size = 22,
}: {
  compound: AnyCompound;
  size?: number;
}) {
  const { letter, name, colour } = COMPOUNDS[compound];
  return (
    <span
      title={name}
      className="inline-grid shrink-0 place-items-center rounded-full font-bold leading-none"
      style={{
        width: size,
        height: size,
        fontSize: size * 0.62,
        background: colour,
        color: ON_COMPOUND,
      }}
    >
      {letter}
    </span>
  );
}

export function Button({
  children,
  onClick,
  kind = "plain",
  disabled,
  pressed,
  label,
}: {
  children: ReactNode;
  onClick: () => void;
  kind?: "plain" | "main";
  disabled?: boolean;
  pressed?: boolean;
  label?: string;
}) {
  const look =
    kind === "main"
      ? "bg-race-deep text-chalk font-bold hover:bg-chalk hover:text-tarmac"
      : "border border-edge text-chalk hover:bg-rail aria-pressed:bg-chalk aria-pressed:text-tarmac";
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      aria-pressed={pressed}
      aria-label={label}
      className={`min-h-9 cursor-pointer rounded px-3 py-1.5 disabled:cursor-not-allowed disabled:opacity-50 ${look}`}
    >
      {children}
    </button>
  );
}

export function Field({
  label,
  children,
}: {
  label: string;
  children: ReactNode;
}) {
  return (
    <label className="flex flex-col gap-1 text-sm text-mist">
      {label}
      {children}
    </label>
  );
}

export const inputLook =
  "min-h-9 rounded border border-edge bg-tarmac px-2 text-[0.9375rem] text-chalk";

export function Trouble({
  problem,
  retry,
}: {
  problem: Problem;
  retry?: () => void;
}) {
  return (
    <div
      role="alert"
      className="flex max-w-prose flex-col items-start gap-2 border-l-4 border-alarm bg-wall px-4 py-3"
    >
      <p className="font-bold">{problem.error}</p>
      <p className="text-mist">{problem.next_step}</p>
      {retry && <Button onClick={retry}>Try again</Button>}
    </div>
  );
}

const LIGHTS = 5;

/**
 * Start lights. One comes on for every fifth of the work that is really done. Without a job there is
 * nothing to measure, so there are no lights. `gantry` is the large form, for a view that has to wait.
 */
export function Working({
  job,
  what,
  gantry = false,
}: {
  job?: Job;
  what: string;
  gantry?: boolean;
}) {
  const progress = job?.progress ?? 0;
  const share = Math.round(progress * 100);
  const text = job?.message ?? what;
  if (!job)
    return (
      <p role="status" className="py-3 text-mist">
        {text}
      </p>
    );
  return (
    <div
      role="status"
      className={
        gantry
          ? "carbon flex flex-col items-center gap-7 px-4 py-14 text-center sm:py-20"
          : "flex flex-wrap items-center gap-x-5 gap-y-3 py-3"
      }
    >
      <div
        aria-hidden="true"
        className={`flex bg-wall ${gantry ? "gap-2.5 p-3 sm:gap-5 sm:p-5" : "gap-1.5 rounded p-2"}`}
      >
        {Array.from({ length: LIGHTS }, (_, i) => (
          <span
            key={i}
            className={`rounded-full transition-colors duration-(--quick) ${gantry ? "size-11 sm:size-20" : "size-6"} ${progress * LIGHTS >= i + 1 ? "bg-race shadow-[0_0_1.4em_var(--race)]" : "bg-rail"}`}
          />
        ))}
      </div>
      <p className={gantry ? "text-lg" : ""}>
        {text}, {share}%
      </p>
    </div>
  );
}

export function Panel({
  title,
  note,
  children,
  aside,
}: {
  title: string;
  note?: string;
  children: ReactNode;
  aside?: ReactNode;
}) {
  return (
    <section className="flex min-w-0 flex-col gap-3">
      <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-2">
        <div>
          <h2 className="title text-[1.75rem]">{title}</h2>
          {note && <p className="max-w-prose text-mist">{note}</p>}
        </div>
        {aside}
      </div>
      {children}
    </section>
  );
}
