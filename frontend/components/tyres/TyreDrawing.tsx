import { THEME } from "@/lib/theme";

/** A tyre from the side. The tread gets thinner as the curve says. */
export function TyreDrawing({
  colour,
  worn,
}: {
  colour: string;
  worn: number;
}) {
  const outer = 46 - worn * 9;
  return (
    <svg viewBox="-50 -50 100 100" className="size-full" aria-hidden="true">
      <circle
        r={46}
        fill="none"
        stroke={THEME.edge}
        strokeDasharray="1.5 2"
        strokeWidth={0.6}
      />
      <circle r={outer} fill={THEME.rail} />
      <circle r={36} fill={THEME.wall} />
      <circle
        r={31}
        fill="none"
        stroke={colour}
        strokeWidth={4}
        strokeDasharray="62 35.4"
        strokeDashoffset={-17}
      />
      <circle r={24} fill={THEME.edge} />
      <circle r={21.5} fill={THEME.stripe} />
      {Array.from({ length: 10 }, (_, i) => (
        <path
          key={i}
          d="M0 -5V-22"
          stroke={THEME.edge}
          strokeWidth={2.4}
          transform={`rotate(${i * 36})`}
        />
      ))}
      <circle r={5.5} fill={THEME.mist} />
    </svg>
  );
}
