import type { Driver } from "@/lib/api";
import { finishText } from "@/lib/format";
import { useInView } from "@/lib/motion";
import { usePhotos } from "@/lib/media";
import { teamColour, textOn } from "@/lib/theme";

/**
 * Every car as a card, in finishing order. They are radio buttons underneath, so arrow keys, screen
 * readers and touch work as anywhere else.
 */
export function DriverPicker({
  drivers,
  selected,
  onSelect,
}: {
  drivers: Driver[];
  selected: string;
  onSelect: (code: string) => void;
}) {
  const list = useInView<HTMLDivElement>(selected);
  return (
    <fieldset className="min-w-0">
      <legend className="sr-only">Driver</legend>
      <div
        ref={list}
        className="-mx-4 flex snap-x scroll-px-4 items-end gap-1 overflow-x-auto px-4 pt-1 pb-2 [scrollbar-width:thin] sm:-mx-8 sm:scroll-px-8 sm:px-8 xl:mx-0 xl:px-0"
      >
        {drivers.map((d) => (
          <label
            key={d.code}
            data-chosen={d.code === selected}
            className="group/card relative min-w-17 flex-1 cursor-pointer snap-start lg:min-w-14"
          >
            <input
              type="radio"
              name="driver"
              value={d.code}
              checked={d.code === selected}
              onChange={() => onSelect(d.code)}
              aria-label={`${d.code}, ${d.name}, ${d.team}, ${finishText(d)}`}
              className="peer absolute inset-0 z-1 cursor-pointer opacity-0"
            />
            <DriverTile driver={d} />
          </label>
        ))}
      </div>
    </fieldset>
  );
}

/** A face, or the number: complete without a photograph. */
function DriverTile({ driver }: { driver: Driver }) {
  const colour = teamColour(driver);
  const photo = usePhotos().get("driver", driver.photo);
  return (
    <span
      aria-hidden="true"
      style={
        { "--team": colour, "--on-team": textOn(colour) } as React.CSSProperties
      }
      className="block border-b-4 border-(--team) bg-wall text-mist transition-colors duration-(--quick) group-hover/card:bg-rail peer-checked:bg-(--team) peer-checked:text-(--on-team) peer-focus-visible:outline-2 peer-focus-visible:-outline-offset-2 peer-focus-visible:outline-chalk"
    >
      <span className="relative block aspect-square overflow-hidden">
        {photo ? (
          // eslint-disable-next-line @next/next/no-img-element -- files of the static export
          <img
            src={photo.small}
            alt=""
            width={192}
            height={192}
            className="size-full object-cover opacity-80 grayscale-40 transition-[opacity,filter] duration-(--quick) group-hover/card:opacity-100 group-hover/card:grayscale-0 group-has-checked/card:opacity-100 group-has-checked/card:grayscale-0"
          />
        ) : (
          <span className="title grid size-full place-items-center text-[2.6rem] text-edge group-has-checked/card:text-(--on-team)/85">
            {driver.number}
          </span>
        )}
      </span>
      <span className="flex items-baseline justify-between gap-1 px-1.5 pt-1 pb-0.5">
        <span className="title text-2xl text-chalk group-has-checked/card:text-(--on-team)">
          {driver.code}
        </span>
        <span className="text-xs">
          {driver.status === "finished" ? driver.finish : "Out"}
        </span>
      </span>
    </span>
  );
}
