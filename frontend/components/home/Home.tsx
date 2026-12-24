"use client";

import { useMemo } from "react";
import { api, type Outline, type RaceSummary } from "@/lib/api";
import { useLoad } from "@/lib/hooks";
import { Trouble, Working } from "@/components/ui";
import { Downloads } from "./Downloads";
import { Hero } from "./Hero";
import { RaceList } from "./RaceList";

export type Outlines = Map<string, Outline["points"]>;

export function Home() {
  const races = useLoad("races", api.races);
  const drawn = useLoad(
    races.state === "ready" ? "outlines" : null,
    api.outlines,
  );
  const outlines = useMemo<Outlines>(
    () =>
      new Map(
        drawn.state === "ready"
          ? drawn.data.map((o) => [o.race_id, o.points])
          : [],
      ),
    [drawn],
  );
  const reload = () => {
    races.retry();
    drawn.retry();
  };
  const stored = races.state === "ready" ? races.data : undefined;
  return (
    <>
      <Hero races={stored} />
      {races.state === "loading" && <Working what="Loading races" />}
      {races.state === "error" && (
        <Trouble problem={races.problem} retry={races.retry} />
      )}
      {stored && (
        <div className="flex flex-col gap-16">
          <RaceList races={stored} outlines={outlines} />
          <Downloads races={stored} onDone={reload} />
        </div>
      )}
    </>
  );
}

/** The newest real race, or the demo when there is nothing else. */
export function newest(races: RaceSummary[]): RaceSummary | undefined {
  const real = races.filter((r) => !r.is_synthetic);
  return (real.length ? real : races).at(-1);
}
