import type { Driver } from "@/lib/api";
import { usePhotos } from "@/lib/media";
import { teamColour, textOn } from "@/lib/theme";

/**
 * A driver's face, or a card with the number in the team's colour. Both are the finished design. The
 * name always stands beside it, so it is decoration for a screen reader.
 */
export function Portrait({
  driver,
  size,
  className = "",
}: {
  driver: Driver;
  size: number;
  className?: string;
}) {
  const photo = usePhotos().get("driver", driver.photo);
  const colour = teamColour(driver);
  return (
    <span
      aria-hidden="true"
      className={`relative inline-grid shrink-0 place-items-center overflow-hidden ${className}`}
      style={{ width: size, height: size, background: colour }}
    >
      {photo ? (
        // eslint-disable-next-line @next/next/no-img-element -- files of the static export
        <img
          src={photo.small}
          alt=""
          width={size}
          height={size}
          loading="lazy"
          className="size-full object-cover"
        />
      ) : (
        <span
          className="title"
          style={{ fontSize: size * 0.62, color: textOn(colour) }}
        >
          {driver.number}
        </span>
      )}
    </span>
  );
}
