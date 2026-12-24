import Link from "next/link";
import type { ReactNode } from "react";
import { api, type Driver, type RaceDetail } from "@/lib/api";
import { useLoad } from "@/lib/hooks";
import { teamColour } from "@/lib/theme";
import { kilometres } from "@/lib/track";
import { Circuit } from "@/components/track/Circuit";
import { Credit } from "@/components/media/Credit";
import { usePhotos } from "@/lib/media";
import { Portrait } from "@/components/media/Portrait";
import { TrackCaption } from "@/components/track/TrackCaption";

const date = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "long",
  year: "numeric",
  timeZone: "UTC",
});
const INTERRUPTIONS = {
  sc: ["Safety Car", "Safety Cars"],
  vsc: ["VSC", "VSCs"],
  red: ["red flag", "red flags"],
} as const;

function interruptions(race: RaceDetail): string {
  const found = Object.entries(INTERRUPTIONS).flatMap(([kind, [one, many]]) => {
    const n = race.periods.filter((p) => p.status === kind).length;
    return n ? [`${n} ${n === 1 ? one : many}`] : [];
  });
  return found.join(", ") || "None";
}

const degrees = (value: number | null) =>
  value === null ? "Unknown" : `${value.toFixed(0)} °C`;

/** Where and when, what it was like, and who won. */
export function RaceHeader({ race }: { race: RaceDetail }) {
  const { summary, conditions } = race;
  const track = useLoad(summary.has_track ? summary.race_id : null, () =>
    api.track(summary.race_id),
  );
  const shape = track.state === "ready" ? track.data : undefined;
  const measuredOn = race.drivers.find((d) => d.code === shape?.driver);
  const podium = race.drivers.filter(
    (d) => d.status === "finished" && d.finish !== null && d.finish <= 3,
  );
  const photos = usePhotos();
  const scene = summary.is_synthetic
    ? undefined
    : photos.get("circuit", summary.circuit);
  return (
    <section className="carbon relative -mx-4 overflow-hidden sm:-mx-8 xl:mx-[calc(50%-50vw)]">
      {scene && (
        <div
          aria-hidden="true"
          className="absolute inset-y-0 left-0 w-full lg:w-2/3"
        >
          {/* eslint-disable-next-line @next/next/no-img-element -- files of the static export */}
          <img
            src={scene.large}
            alt=""
            className="size-full object-cover opacity-75 [mask-image:linear-gradient(100deg,black_35%,transparent_92%)]"
            style={{ objectPosition: `50% ${scene.focus * 100}%` }}
          />
          <div className="absolute inset-0 bg-linear-to-t from-tarmac via-tarmac/45 to-tarmac/65" />
        </div>
      )}
      <div className="relative mx-auto grid max-w-[1600px] px-4 sm:px-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,34rem)]">
        <div className="z-1 flex flex-col gap-4 pt-4 pb-4">
          <div>
            <div className="flex flex-wrap items-baseline gap-x-4 text-chalk/85">
              <Link
                href={`/?season=${summary.is_synthetic ? "Demo" : summary.season}`}
                className="underline decoration-edge underline-offset-4 hover:text-chalk"
              >
                All races
              </Link>
              <span>
                {summary.is_synthetic
                  ? "Invented race"
                  : `Round ${summary.round}, ${date.format(new Date(summary.start_time))}`}
              </span>
              {scene && <Credit photo={scene} />}
            </div>
            <h1 className="title pt-2 text-[clamp(2.75rem,5vw,4.75rem)] text-balance">
              {summary.name} {summary.is_synthetic ? "" : summary.season}
            </h1>
          </div>
          <Podium drivers={podium} synthetic={summary.is_synthetic} />
          <dl className="flex flex-wrap items-end gap-x-7 gap-y-2">
            <Fact name="Circuit">{summary.circuit_name}</Fact>
            <Fact name="Laps">{race.laps}</Fact>
            {shape && (
              <Fact name="Lap length">{kilometres(shape.length_m)}</Fact>
            )}
            <Fact name="Track">{degrees(conditions.track_c)}</Fact>
            <Fact name="Air">{degrees(conditions.air_c)}</Fact>
            <Fact name="Rain">{conditions.rain ? "Yes" : "None"}</Fact>
            <Fact name="Interruptions">{interruptions(race)}</Fact>
          </dl>
        </div>
        <div
          className={`relative ${summary.has_track ? "h-44 sm:h-80 lg:h-auto" : ""}`}
        >
          {shape && (
            <>
              <div className="absolute inset-x-0 top-0 bottom-10">
                <Circuit
                  track={shape}
                  name={summary.circuit_name}
                  colour={teamColour(
                    measuredOn ?? { team: "", team_colour: null },
                  )}
                />
              </div>
              <div className="pointer-events-none absolute inset-x-0 bottom-3 lg:text-right">
                <TrackCaption track={shape} race={summary} />
              </div>
            </>
          )}
        </div>
      </div>
    </section>
  );
}

function Fact({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div>
      <dt className="text-sm text-mist">{name}</dt>
      <dd className="text-lg leading-tight font-bold">{children}</dd>
    </div>
  );
}

function Podium({
  drivers,
  synthetic,
}: {
  drivers: Driver[];
  synthetic: boolean;
}) {
  if (!drivers.length) return null;
  return (
    <ol
      aria-label="Podium"
      className="flex gap-x-2 gap-y-2 pl-2 sm:flex-wrap sm:gap-x-3"
    >
      {drivers.map((d) => (
        <li
          key={d.code}
          className="slab flex items-center gap-2 py-1.5 pr-3 pl-3 sm:gap-3 sm:pr-5 sm:pl-4"
        >
          <span
            aria-hidden="true"
            className="absolute inset-y-0 left-0 w-1.5 -skew-x-12"
            style={{ background: teamColour(d) }}
          />
          <span className="title text-3xl sm:text-4xl">{d.finish}</span>
          {!synthetic && <Portrait driver={d} size={38} />}
          <span className="title text-xl sm:hidden" aria-hidden="true">
            {d.code}
          </span>
          <span className="sr-only leading-tight sm:not-sr-only">
            <span className="block font-bold">{d.name}</span>
            <span className="block text-sm text-mist">{d.team}</span>
          </span>
        </li>
      ))}
    </ol>
  );
}
