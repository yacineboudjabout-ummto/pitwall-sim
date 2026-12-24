"use client";

import { useMemo } from "react";
import { BufferAttribute, BufferGeometry, Color, DoubleSide } from "three";
import { THEME } from "@/lib/theme";
import { HALF_WIDTH, type Shape } from "@/lib/track";

/** Two vertices per station, joined into a closed band. */
export function band(vertices: Float32Array, colours: Float32Array, n: number) {
  const index = [];
  for (let i = 0; i < n; i++) {
    const [a, b] = [i * 2, ((i + 1) % n) * 2];
    index.push(a, a + 1, b, b, a + 1, b + 1);
  }
  const made = new BufferGeometry();
  made.setAttribute("position", new BufferAttribute(vertices, 3));
  made.setAttribute("color", new BufferAttribute(colours, 4));
  made.setIndex(index);
  return made;
}

export const chalk = new Color(THEME.chalk);
const mist = new Color(THEME.mist);

const CELL = 0.2;
const REACH = 1.4;

/** A faint grid that ends in the dark, so that the turning can be felt. */
export function Ground({ floor }: { floor: number }) {
  const made = useMemo(() => {
    const [vertices, colours]: [number[], number[]] = [[], []];
    const line = new Color(THEME.edge);
    const add = (x: number, z: number) => {
      vertices.push(x, floor, z);
      const near = Math.max(0, 1 - Math.hypot(x, z) / REACH);
      colours.push(line.r, line.g, line.b, near * 0.42);
    };
    const count = Math.round(REACH / CELL);
    // Short pieces, so that each line fades along its length.
    for (let i = -count; i <= count; i++)
      for (let j = -count; j < count; j++) {
        const [a, b, c] = [i * CELL, j * CELL, (j + 1) * CELL];
        add(a, b);
        add(a, c);
        add(b, a);
        add(c, a);
      }
    const grid = new BufferGeometry();
    grid.setAttribute(
      "position",
      new BufferAttribute(new Float32Array(vertices), 3),
    );
    grid.setAttribute(
      "color",
      new BufferAttribute(new Float32Array(colours), 4),
    );
    return grid;
  }, [floor]);
  return (
    <lineSegments geometry={made}>
      <lineBasicMaterial vertexColors transparent depthWrite={false} />
    </lineSegments>
  );
}

/** A curtain from the road to the ground, so that heights can be seen. */
export function Walls({ shape }: { shape: Shape }) {
  const made = useMemo(() => {
    const n = shape.points.length;
    const [vertices, colours] = [
      new Float32Array(n * 6),
      new Float32Array(n * 8),
    ];
    shape.points.forEach(([x, y, z], i) => {
      vertices.set([x, y, z, x, shape.floor, z], i * 6);
      const top = 0.34 + shape.relief[i]! * 0.3;
      colours.set(
        [mist.r, mist.g, mist.b, top, mist.r, mist.g, mist.b, 0],
        i * 8,
      );
    });
    return band(vertices, colours, n);
  }, [shape]);
  return (
    <mesh geometry={made}>
      <meshBasicMaterial
        vertexColors
        transparent
        depthWrite={false}
        side={DoubleSide}
      />
    </mesh>
  );
}

export function plain(shape: Shape): Float32Array {
  const colours = new Float32Array(shape.points.length * 8);
  shape.relief.forEach((relief, i) => {
    const base = 0.66 + relief * 0.34;
    const own = [chalk.r * base, chalk.g * base, chalk.b * base, 1];
    colours.set([...own, ...own], i * 8);
  });
  return colours;
}

export function StartLine({ shape }: { shape: Shape }) {
  const [x, y, z] = shape.points[0]!;
  const [sx, sz] = shape.side[0]!;
  return (
    <mesh position={[x, y + 0.012, z]} rotation={[0, Math.atan2(-sz, sx), 0]}>
      <boxGeometry args={[HALF_WIDTH * 5.2, 0.024, 0.012]} />
      <meshBasicMaterial color={THEME.chalk} />
    </mesh>
  );
}

/** The road itself, brighter where it is higher. */
export function roadGeometry(shape: Shape): BufferGeometry {
  const n = shape.points.length;
  const vertices = new Float32Array(n * 6);
  shape.points.forEach(([x, y, z], i) => {
    const [sx, sz] = shape.side[i]!.map((v) => v * HALF_WIDTH) as [
      number,
      number,
    ];
    vertices.set([x + sx, y, z + sz, x - sx, y, z - sz], i * 6);
  });
  return band(vertices, plain(shape), n);
}
