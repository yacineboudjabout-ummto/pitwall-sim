import type { Advice, Driver } from "@/lib/api";
import { percent } from "@/lib/format";
import { usePhotos } from "@/lib/media";
import { teamColour, textOn } from "@/lib/theme";
import { Credit } from "./media/Credit";
import { Tyre } from "./ui";

/**
 * The engine's advice, set like the board a team hangs over the pit wall: a driver, a lap, a tyre,
 * readable at speed.
 */
export function Board({ advice, driver }: { advice: Advice; driver: Driver }) {
  const { strategy } = advice.plan;
  const stops = strategy.stops ?? [];
  const { outcome } = advice;
  const photos = usePhotos();
  const face = photos.get("driver", driver.photo);
  const car = photos.get("car", driver.car_photo);
  const colour = teamColour(driver);
  return (
    <article className="overflow-hidden bg-wall">
      <div className="grid sm:grid-cols-[11rem_minmax(0,1fr)]">
        <div
          className="relative h-44 overflow-hidden sm:h-full sm:min-h-64"
          style={{ background: colour }}
        >
          {face ? (
            // eslint-disable-next-line @next/next/no-img-element -- files of the static export
            <img
              src={face.large}
              alt=""
              className="absolute inset-0 size-full object-cover object-[50%_18%]"
            />
          ) : (
            <span
              aria-hidden="true"
              className="title absolute inset-0 grid place-items-center text-[8rem]"
              style={{ color: textOn(colour) }}
            >
              {driver.number}
            </span>
          )}
          <span
            className="absolute inset-x-0 bottom-0 h-2"
            style={{ background: colour }}
          />
        </div>
        <div className="relative flex min-w-0 flex-col justify-between gap-5 p-4 sm:p-6">
          {car && (
            // eslint-disable-next-line @next/next/no-img-element -- files of the static export
            <img
              src={car.large}
              alt=""
              className="pointer-events-none absolute inset-y-0 right-0 hidden h-full w-3/5 object-cover opacity-55 [mask-image:linear-gradient(90deg,transparent_5%,black_70%)] xl:block"
            />
          )}
          <div className="relative">
            <p className="flex flex-wrap items-baseline gap-x-3">
              <span className="title text-4xl">{driver.name}</span>
              <span className="text-mist">{driver.team}</span>
            </p>
            <p className="pt-1 font-bold text-call">
              The engine’s plan before the race
            </p>
          </div>
          <ol
            className="title relative flex flex-wrap items-stretch gap-1.5 text-call"
            aria-label={`Advice for ${advice.driver}: ${advice.plan.label}`}
          >
            <Plate label="Start">
              <Tyre compound={strategy.start} size={50} />
            </Plate>
            {stops.map((s) => (
              <Plate key={s.lap} label="Box, lap">
                <span className="text-[4.6rem] leading-[0.76]">{s.lap}</span>
                <Tyre compound={s.compound} size={50} />
              </Plate>
            ))}
            {!stops.length && (
              <Plate label="Stops">
                <span className="text-5xl">none</span>
              </Plate>
            )}
          </ol>
          <dl className="relative flex flex-wrap gap-x-7 gap-y-2">
            {[
              ["Usual place", `P${outcome.position_p50}`],
              [
                "80% of races",
                `P${outcome.position_p10} to P${outcome.position_p90}`,
              ],
              ["Win", percent(outcome.win.value)],
              ["Podium", percent(outcome.podium.value)],
              ["Points", percent(outcome.in_points.value)],
            ].map(([name, value]) => (
              <div key={name}>
                <dt className="text-sm text-chalk/80">{name}</dt>
                <dd className="text-xl leading-tight font-bold">{value}</dd>
              </div>
            ))}
          </dl>
          {advice.too_close && (
            <p className="relative text-call">
              Too close to call. Other plans are as good, so treat this as one
              of several.
            </p>
          )}
        </div>
      </div>
      {(face ?? car) && (
        <div className="flex flex-wrap gap-x-6 bg-tarmac pt-1.5">
          {face && <Credit photo={face} what="Driver" />}
          {car && (
            <span className="hidden xl:block">
              <Credit photo={car} what={`Car, ${car.shows}`} />
            </span>
          )}
        </div>
      )}
    </article>
  );
}

/** One plate of the board. */
function Plate({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <li className="flex flex-col justify-between gap-2 border border-call/45 bg-tarmac/90 px-3.5 pt-2 pb-3">
      <span className="font-sans text-sm font-normal not-italic">{label}</span>
      <span className="flex items-center gap-3">{children}</span>
    </li>
  );
}
