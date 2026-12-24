"use client";

import Link from "next/link";
import type { RaceSummary } from "@/lib/api";
import { useAddress } from "@/lib/address";
import { THEME } from "@/lib/theme";
import { outlinePath } from "@/lib/track";
import { usePhotos } from "@/lib/media";
import { inputLook } from "@/components/ui";
import type { Outlines } from "./Home";

const nameOf = (races: RaceSummary[]) =>
  races[0]!.is_synthetic ? "Demo" : String(races[0]!.season);
const plainText = (text: string) =>
  text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
const day = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "long",
  timeZone: "UTC",
});

export function RaceList({
  races,
  outlines,
}: {
  races: RaceSummary[];
  outlines: Outlines;
}) {
  const [params, set] = useAddress();
  const seasons = [...Map.groupBy(races, (r) => r.season)]
    .sort(([a], [b]) => b - a)
    .map(([, own]) => own);
  const query = plainText(params.get("q") ?? "");
  const chosen =
    seasons.find((own) => nameOf(own) === params.get("season")) ?? seasons[0];
  // A search looks through every season.
  const shown = query
    ? seasons
        .map((own) =>
          own.filter((r) =>
            plainText(`${r.name} ${r.circuit_name} ${r.season}`).includes(
              query,
            ),
          ),
        )
        .filter((own) => own.length)
    : chosen
      ? [chosen]
      : [];

  return (
    <section id="races" className="flex scroll-mt-6 flex-col gap-8">
      <div className="flex flex-wrap items-end justify-between gap-x-10 gap-y-4">
        {seasons.length > 1 && (
          <div role="group" aria-label="Season" className="flex pl-1.5">
            {seasons.map((own) => {
              const name = nameOf(own);
              const active = !query && own === chosen;
              return (
                <button
                  key={name}
                  type="button"
                  aria-pressed={active}
                  onClick={() => set({ season: name, q: null })}
                  className={`slab title mr-1 cursor-pointer px-2.5 py-2.5 text-xl sm:px-6 sm:text-3xl ${active ? "[--slab:var(--race-deep)]" : "text-mist hover:text-chalk hover:[--slab:var(--rail)]"}`}
                >
                  {name}
                </button>
              );
            })}
          </div>
        )}
        <label className="flex w-full flex-col gap-1 text-sm text-mist sm:w-72">
          Find a race or circuit
          <input
            type="search"
            value={params.get("q") ?? ""}
            onChange={(e) => set({ q: e.target.value })}
            placeholder="Spa, Monaco, Japanese"
            className={`${inputLook} min-h-11`}
          />
        </label>
      </div>
      {!shown.length && (
        <p role="status" className="text-lg">
          No stored race matches “{params.get("q")}”.
        </p>
      )}
      {shown.map((own) => (
        <div key={nameOf(own)} className="flex flex-col gap-4">
          <h2 className="title text-4xl">
            {own[0]!.is_synthetic
              ? "Demo, invented data"
              : `${own[0]!.season} season`}
          </h2>
          <ul className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,16.5rem),1fr))] gap-3">
            {own.map((race) => (
              <li key={race.race_id}>
                <Card race={race} points={outlines.get(race.race_id)} />
              </li>
            ))}
          </ul>
        </div>
      ))}
    </section>
  );
}

function Card({
  race,
  points,
}: {
  race: RaceSummary;
  points?: [number, number][];
}) {
  const photos = usePhotos();
  const photo = race.is_synthetic
    ? undefined
    : photos.get("circuit", race.circuit);
  return (
    <Link
      href={`/race/?id=${race.race_id}`}
      className="group relative flex h-60 flex-col justify-end overflow-hidden bg-wall p-4 transition-colors duration-(--quick) hover:bg-rail"
    >
      {photo && (
        <>
          {/* eslint-disable-next-line @next/next/no-img-element -- files of the static export */}
          <img
            src={photo.small}
            alt=""
            loading="lazy"
            className="absolute inset-0 size-full object-cover opacity-90 transition-[opacity,scale] duration-(--scene) ease-arrive group-hover:scale-105 group-hover:opacity-100"
            style={{ objectPosition: `50% ${photo.focus * 100}%` }}
          />
          <span className="absolute inset-0 bg-linear-to-t from-tarmac from-5% via-tarmac/45 to-tarmac/20" />
        </>
      )}
      <span
        aria-hidden="true"
        className="title absolute top-3 left-4 text-5xl text-chalk/80 transition-colors duration-(--quick) group-hover:text-chalk"
      >
        {race.round}
      </span>
      {points && (
        <svg
          viewBox="-30 -30 1060 1060"
          aria-hidden="true"
          className="absolute top-3 right-3 h-32 w-44 overflow-visible"
          fill="none"
          strokeLinejoin="round"
        >
          <path
            d={outlinePath(points)}
            stroke={THEME.chalk}
            strokeWidth={24}
            opacity={0.85}
          />
          <path
            d={outlinePath(points)}
            pathLength={1}
            className="lap-line"
            stroke={THEME.race}
            strokeWidth={34}
          />
        </svg>
      )}
      <span className="title relative text-[1.9rem]">{race.name}</span>
      <span className="relative flex justify-between gap-3 pt-1.5 text-sm text-chalk/85">
        <span>{race.circuit_name}</span>
        <span>
          {race.quality !== "ok" ? (
            <span className="text-alarm">
              {race.quality === "degraded" ? "Data gaps" : "Unusable data"}
            </span>
          ) : race.is_synthetic ? (
            "Synthetic"
          ) : (
            day.format(new Date(race.start_time))
          )}
        </span>
      </span>
    </Link>
  );
}
