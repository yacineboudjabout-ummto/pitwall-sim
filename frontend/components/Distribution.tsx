import type { Outcome } from "@/lib/api";
import { THEME } from "@/lib/theme";

/** Chance of every finishing place. Bars, because places are whole numbers. */
export function Distribution({
  outcome,
  peak,
  label,
  ghost,
}: {
  outcome: Outcome;
  /** An earlier answer, drawn as an outline behind the new one. */
  ghost?: Outcome;
  /** Share drawn at full height, so that several charts can be compared. */
  peak: number;
  label: string;
}) {
  const n = outcome.positions.length;
  const slot = 100 / n;
  const best = outcome.positions.indexOf(Math.max(...outcome.positions));
  return (
    <figure>
      <svg
        viewBox="0 0 100 34"
        className="w-full"
        role="img"
        aria-label={`${label}: usually P${outcome.position_p50}, in 80% of races P${outcome.position_p10} to P${outcome.position_p90}`}
      >
        {outcome.positions.map((share, i) => {
          const h = (share / peak) * 26;
          const inside =
            i + 1 >= outcome.position_p10 && i + 1 <= outcome.position_p90;
          return (
            <g key={i}>
              {/* A bar of full height, scaled, so that a change can be seen moving. */}
              <rect
                className="grow-up"
                x={i * slot + slot * 0.1}
                y={2}
                width={slot * 0.8}
                height={26}
                style={{ transform: `scaleY(${Math.max(h, 0.15) / 26})` }}
                fill={inside ? THEME.call : THEME.callQuiet}
              >
                <title>{`P${i + 1}: ${(share * 100).toFixed(1)}%`}</title>
              </rect>
              {ghost && (
                <path
                  d={`M${i * slot},${28 - ((ghost.positions[i] ?? 0) / peak) * 26}h${slot}`}
                  stroke={THEME.chalk}
                  strokeWidth={0.5}
                />
              )}
            </g>
          );
        })}
        {[0, best, n - 1]
          .filter((v, i, all) => all.indexOf(v) === i)
          .filter((v) => v === 0 || v === n - 1 || (v > 1 && v < n - 2))
          .map((i) => (
            <text
              key={i}
              x={(i + 0.5) * slot}
              y={33}
              fontSize={4}
              fill={THEME.mist}
              textAnchor="middle"
            >
              {i + 1}
            </text>
          ))}
      </svg>
    </figure>
  );
}
