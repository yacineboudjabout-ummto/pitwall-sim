import { useMemo } from "react";
import { FRAME, HALF_WIDTH, project, type Shape } from "@/lib/track";
import { THEME } from "@/lib/theme";

const STEP = 2;
/** Colours mixed beforehand: see-through pieces would show their seams. */
const mix = (colour: string, share: number) =>
  `color-mix(in srgb, ${colour} ${Math.round(share * 100)}%, ${THEME.tarmac})`;

/**
 * The circuit as an SVG, seen from the same place as the 3D scene. It is there first, and it stays
 * where there is no WebGL.
 */
export function TrackDrawing({ shape, yaw }: { shape: Shape; yaw: number }) {
  const parts = useMemo(() => {
    const at = project(yaw);
    const { points, side, floor } = shape;
    const n = points.length;
    const edge = (i: number, way: number) => {
      const [x, y, z] = points[i % n]!;
      const [sx, sz] = side[i % n]!;
      return at([x + sx * HALF_WIDTH * way, y, z + sz * HALF_WIDTH * way]);
    };
    const text = (p: readonly [number, number, number]) =>
      `${p[0].toFixed(2)},${p[1].toFixed(2)}`;
    const pieces = [];
    for (let i = 0; i < n; i += STEP) {
      const j = i + STEP;
      const [a, b] = [points[i]!, points[j % n]!];
      const low = [at([b[0], floor, b[2]]), at([a[0], floor, a[2]])] as const;
      pieces.push({
        key: i,
        depth: at(a)[2],
        relief: shape.relief[i]!,
        wall: `M${text(at(a))}L${text(at(b))}L${text(low[0])}L${text(low[1])}Z`,
        road: `M${text(edge(i, 1))}L${text(edge(j, 1))}L${text(edge(j, -1))}L${text(edge(i, -1))}Z`,
      });
    }
    // Far pieces first, so that near ones cover them.
    pieces.sort((a, b) => b.depth - a.depth);
    const across = [edge(0, 2.6), edge(0, -2.6)] as const;
    return { pieces, start: `M${text(across[0])}L${text(across[1])}` };
  }, [shape, yaw]);

  return (
    <svg
      viewBox={`0 0 ${FRAME.width} ${FRAME.height}`}
      className="absolute inset-0 size-full"
      aria-hidden="true"
    >
      {parts.pieces.map((p) => (
        <g key={p.key}>
          <path d={p.wall} fill={mix(THEME.mist, 0.13 + p.relief * 0.12)} />
          <path
            d={p.road}
            fill={mix(THEME.chalk, 0.62 + p.relief * 0.38)}
            stroke={mix(THEME.chalk, 0.62 + p.relief * 0.38)}
            strokeWidth={0.2}
          />
        </g>
      ))}
      <path d={parts.start} stroke={THEME.chalk} strokeWidth={0.7} />
    </svg>
  );
}
