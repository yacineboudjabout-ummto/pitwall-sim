import type { Track } from "./api";

/** Heights are drawn this many times too tall, and the page says so. */
export const TALLER = 3;
/** Half the drawn width of the road, against a circuit of radius 1. The real width is unknown. */
export const HALF_WIDTH = 0.02;
/** The picture frame that always fits: wider or narrower boxes leave room around it. */
export const FRAME = { width: 160, height: 106 };
export const PITCH = 0.62;
const VIEW = 0.352;
const DISTANCE = 4.35;
/** Ground and lowest road, placed so that the middle of the drawing is the middle of the frame. */
const FLOOR = -0.1;
const LOWEST = 0.03;

export interface Shape {
  /** Points as [x, height, z] with y up, scaled to a radius of 1. */
  points: [number, number, number][];
  /** Sideways unit vectors on the ground, one per point. */
  side: [number, number][];
  floor: number;
  /** 0 at the lowest point, 1 at the highest. */
  relief: number[];
}

export function shapeOf(track: Track): Shape {
  const radius = Math.max(...track.x.map((x, i) => Math.hypot(x, track.y[i]!)));
  const points = track.x.map((x, i): [number, number, number] => [
    x / radius,
    LOWEST + (track.z[i]! * TALLER) / radius,
    -track.y[i]! / radius,
  ]);
  const n = points.length;
  const side = points.map((_, i): [number, number] => {
    const a = points[(i + n - 1) % n]!;
    const b = points[(i + 1) % n]!;
    const [dx, dz] = [b[0] - a[0], b[2] - a[2]];
    const length = Math.hypot(dx, dz) || 1;
    return [-dz / length, dx / length];
  });
  const top = Math.max(track.climb_m, 1);
  return { points, side, floor: FLOOR, relief: track.z.map((z) => z / top) };
}

/** The camera all drawings share. `yaw` turns it around the circuit. */
export function camera(yaw: number, aspect: number, pitch = PITCH) {
  const frame = FRAME.width / FRAME.height;
  const slope = Math.tan(VIEW / 2) * Math.max(1, frame / aspect);
  return {
    eye: [
      DISTANCE * Math.cos(pitch) * Math.sin(yaw),
      DISTANCE * Math.sin(pitch),
      DISTANCE * Math.cos(pitch) * Math.cos(yaw),
    ] as [number, number, number],
    fov: (2 * Math.atan(slope) * 180) / Math.PI,
  };
}

/** The same picture as the 3D scene, worked out by hand for the SVG drawing. */
export function project(yaw: number) {
  const [sin, cos] = [Math.sin(yaw), Math.cos(yaw)];
  const [up, along] = [Math.sin(PITCH), Math.cos(PITCH)];
  const scale = FRAME.height / 2 / Math.tan(VIEW / 2);
  return ([x, y, z]: readonly [number, number, number]) => {
    const right = x * cos - z * sin;
    const toward = x * sin + z * cos;
    const depth = DISTANCE - toward * along - y * up;
    const high = y * along - toward * up;
    return [
      FRAME.width / 2 + (right * scale) / depth,
      FRAME.height / 2 - (high * scale) / depth,
      depth,
    ] as const;
  };
}

/** Where the car is, as a station with a fraction, once this share of the lap time is gone. */
export function stationAt(time: number[], share: number): number {
  let [low, high] = [0, time.length];
  while (high - low > 1) {
    const middle = (low + high) >> 1;
    if (time[middle]! <= share) low = middle;
    else high = middle;
  }
  const next = low + 1 < time.length ? time[low + 1]! : 1;
  const span = next - time[low]!;
  return low + (span > 0 ? (share - time[low]!) / span : 0);
}

export const outlinePath = (points: [number, number][]) =>
  `M${points.map(([x, y]) => `${x} ${y}`).join("L")}Z`;

export const kilometres = (metres: number) =>
  `${(metres / 1000).toFixed(2)} km`;
