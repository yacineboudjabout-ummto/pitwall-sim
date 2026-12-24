import type { Advice, RaceDetail } from "@/lib/api";
import { finishText, percent } from "@/lib/format";
import { usePhotos } from "@/lib/media";
import { teamColour, textOn } from "@/lib/theme";
import { Credit } from "@/components/media/Credit";

/** Second, first, third: the way a podium stands. */
const STEPS = [
  { rank: 1, height: "h-60 sm:h-72", order: "order-1" },
  { rank: 0, height: "h-68 sm:h-84", order: "order-2" },
  { rank: 2, height: "h-54 sm:h-64", order: "order-3" },
];

/** The three cars most often on the podium in the simulations, by average place. A forecast. */
export function ExpectedPodium({
  race,
  rows,
}: {
  race: RaceDetail;
  rows: Advice[];
}) {
  const photos = usePhotos();
  const three = [...rows]
    .sort((a, b) => b.outcome.podium.value - a.outcome.podium.value)
    .slice(0, 3)
    .sort((a, b) => a.outcome.position.value - b.outcome.position.value);
  const shown = three.flatMap((r) => {
    const car = race.drivers.find((d) => d.code === r.driver)!;
    return photos.get("driver", car.photo) ?? [];
  });
  return (
    <div className="flex max-w-3xl flex-col gap-2">
      <ol
        aria-label="Expected podium"
        data-testid="podium"
        className="flex items-end gap-1.5"
      >
        {STEPS.map(({ rank, height, order }) => {
          const row = three[rank];
          if (!row) return null;
          const car = race.drivers.find((d) => d.code === row.driver)!;
          const photo = photos.get("driver", car.photo);
          const colour = teamColour(car);
          return (
            <li key={row.driver} className={`min-w-0 flex-1 ${order}`}>
              <div
                className={`relative overflow-hidden ${height}`}
                style={{ background: colour }}
              >
                {photo ? (
                  // eslint-disable-next-line @next/next/no-img-element -- files of the static export
                  <img
                    src={photo.large}
                    alt=""
                    className="size-full object-cover object-[50%_15%]"
                  />
                ) : (
                  <span
                    aria-hidden="true"
                    className="title grid h-2/3 place-items-center text-[7rem]"
                    style={{ color: textOn(colour) }}
                  >
                    {car.number}
                  </span>
                )}
                <div className="absolute inset-x-0 bottom-0 bg-linear-to-t from-tarmac from-40% to-transparent px-3 pt-12 pb-2">
                  <p className="title truncate text-3xl sm:text-4xl">
                    {car.code}
                  </p>
                  <p className="text-sm">Really: {finishText(car)}</p>
                </div>
              </div>
              <p className="flex items-baseline justify-between gap-2 border-t-4 border-call bg-wall px-3 py-1 text-call">
                <span className="title text-4xl">{rank + 1}</span>
                <span className="text-lg font-bold">
                  {percent(row.outcome.podium.value)}
                  <span className="sr-only"> chance of a podium</span>
                </span>
              </p>
            </li>
          );
        })}
      </ol>
      <p className="text-sm text-mist">
        Percentages: how often each car is on the podium in the simulations.
      </p>
      {shown.map((p) => (
        <Credit key={p.key} photo={p} what={p.shows} />
      ))}
    </div>
  );
}
