"use client";

import type { RaceSummary, Track } from "@/lib/api";
import { lapTime } from "@/lib/format";
import { useStill, useWebgl } from "@/lib/motion";
import { TALLER } from "@/lib/track";

/** Where the shape comes from, and what about it is not to scale. */
export function TrackCaption({
  track,
  race,
}: {
  track: Track;
  race: RaceSummary;
}) {
  const [webgl, still] = [useWebgl(), useStill()];
  const other =
    !track.is_synthetic && track.race_id !== race.race_id
      ? ` in ${track.race_id.slice(0, 4)}`
      : "";
  return (
    <p className="text-xs text-mist">
      {track.is_synthetic
        ? "Invented circuit. "
        : `Measured on ${track.driver}'s lap ${track.lap}${other}, ${lapTime(track.lap_time_s)}. `}
      Height ×{TALLER}, width not to scale
      {webgl && !still ? ", car 6 times faster than life." : "."}
    </p>
  );
}
