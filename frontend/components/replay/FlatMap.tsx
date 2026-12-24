import type { Place } from "@/lib/timing";
import type { Shape } from "@/lib/track";
import { ON_TYRE, THEME } from "@/lib/theme";

export interface Marker {
  code: string;
  colour: string;
  place: Place;
  out: boolean;
}

/** The race from above. It is there before the 3D scene, and instead of it without WebGL. */
export function FlatMap({
  shape,
  cars,
  selected,
}: {
  shape: Shape;
  cars: Marker[];
  selected: string;
}) {
  const at = (spot: number) => {
    const n = shape.points.length;
    const [low, part] = [Math.floor(spot * n) % n, (spot * n) % 1];
    const [a, b] = [shape.points[low]!, shape.points[(low + 1) % n]!];
    return [
      (a[0] + (b[0] - a[0]) * part) * 100,
      (a[2] + (b[2] - a[2]) * part) * 100,
    ] as const;
  };
  const line = shape.points
    .map(([x, , z]) => `${(x * 100).toFixed(1)},${(z * 100).toFixed(1)}`)
    .join("L");
  const own = cars.filter((c) => !c.out);
  // The chosen car is drawn last, on top.
  own.sort((a, b) => Number(a.code === selected) - Number(b.code === selected));
  return (
    <svg
      viewBox="-125 -110 250 220"
      className="absolute inset-0 size-full"
      aria-hidden="true"
    >
      <path
        d={`M${line}Z`}
        fill="none"
        stroke={THEME.grid}
        strokeWidth={5}
        strokeLinejoin="round"
      />
      {own.map((c) => {
        const [x, y] = at(c.place.spot);
        const mine = c.code === selected;
        return (
          <g key={c.code} transform={`translate(${x} ${y})`}>
            <circle
              r={mine ? 5 : 3.2}
              fill={c.colour}
              stroke={mine ? THEME.chalk : THEME.tarmac}
              strokeWidth={mine ? 1.4 : 0.6}
              opacity={c.place.inPit ? 0.5 : 1}
            />
            {mine && (
              <g transform="translate(7 -7)">
                <rect x={-1} y={-6} width={19} height={9} fill={THEME.chalk} />
                <text fontSize={8} fontWeight={800} fill={ON_TYRE} y={1}>
                  {c.code}
                </text>
              </g>
            )}
          </g>
        );
      })}
    </svg>
  );
}
