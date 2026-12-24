import Link from "next/link";
import { api, type RaceSummary } from "@/lib/api";
import { useLoad } from "@/lib/hooks";
import { THEME } from "@/lib/theme";
import { kilometres } from "@/lib/track";
import { Circuit } from "@/components/track/Circuit";
import { TrackCaption } from "@/components/track/TrackCaption";
import { newest } from "./Home";

/** The question, and the latest circuit turning beside it. */
export function Hero({ races }: { races?: RaceSummary[] }) {
  const race = races && newest(races);
  const track = useLoad(race?.has_track ? race.race_id : null, () =>
    api.track(race!.race_id),
  );
  const real = races?.filter((r) => !r.is_synthetic).length ?? 0;
  return (
    <section className="carbon relative -mx-4 mb-12 overflow-hidden sm:-mx-8 xl:mx-[calc(50%-50vw)]">
      <div className="mx-auto grid max-w-[1600px] px-4 sm:px-8 lg:min-h-[min(74vh,46rem)] lg:grid-cols-[minmax(0,4fr)_minmax(0,7fr)]">
        <div className="z-1 flex flex-col justify-center gap-6 pt-10 lg:py-14">
          <h1 className="title text-[clamp(3.5rem,8.6vw,8.5rem)] text-balance">
            When should they have stopped?
          </h1>
          <p className="max-w-md text-lg text-mist">
            Pick a race. The engine learns from the races before it, drives it
            thousands of times, and puts its strategy next to what the teams
            did.
          </p>
          <div className="flex min-h-12 flex-wrap items-center gap-x-8 gap-y-4 pl-2">
            {race && (
              <Link
                href={`/race/?id=${race.race_id}`}
                className="slab title px-6 py-3 text-2xl [--slab:var(--race-deep)] hover:[--slab:var(--race)]"
              >
                Open {race.name.replace(" Grand Prix", "")}{" "}
                {race.is_synthetic ? "" : race.season}
              </Link>
            )}
            {real > 1 && (
              <a
                href="#races"
                className="font-bold underline decoration-edge underline-offset-8 hover:decoration-chalk"
              >
                Browse {real} races
              </a>
            )}
          </div>
        </div>
        <div className="relative flex flex-col lg:-mr-8 lg:-ml-40">
          {/* The room is kept while the shape is on its way. */}
          {(!race || (race.has_track && track.state === "loading")) && (
            <div className="h-88 sm:h-120 lg:h-auto" />
          )}
          {race && track.state === "ready" && (
            <>
              <div className="h-66 sm:h-98 lg:absolute lg:inset-0 lg:h-auto">
                <Circuit
                  track={track.data}
                  name={race.circuit_name}
                  colour={THEME.race}
                />
              </div>
              <div className="pointer-events-none min-h-22 pb-4 lg:absolute lg:right-8 lg:bottom-0 lg:max-w-xs lg:text-right">
                <p className="title text-3xl">{race.circuit_name}</p>
                <p className="text-sm">
                  {kilometres(track.data.length_m)},{" "}
                  {track.data.climb_m.toFixed(0)} m between lowest and highest
                </p>
                <TrackCaption track={track.data} race={race} />
              </div>
            </>
          )}
        </div>
      </div>
    </section>
  );
}
