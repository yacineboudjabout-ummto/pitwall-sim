"use client";

import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef, type RefObject } from "react";
import {
  type BufferAttribute,
  Color,
  DoubleSide,
  type Mesh,
  type PerspectiveCamera,
} from "three";
import { camera, stationAt, type Shape } from "@/lib/track";
import { chalk, Ground, roadGeometry, StartLine, Walls } from "./parts";

/** Turns per second, and how much faster than life the lap is driven. */
const TURN = 0.012;
export const FASTER = 6;
/** Stations lit behind the car. */
const TRAIL = 46;

export interface SceneProps {
  shape: Shape;
  /** Share of the lap time gone at each station. */
  time: number[];
  lapTime: number;
  colour: string;
  /** Shared with the page: dragging and arrow keys turn it, and so does the scene itself. */
  yawRef: RefObject<number>;
  heldRef: RefObject<boolean>;
  still: boolean;
  running: boolean;
  onReady: () => void;
}

export default function TrackScene(props: SceneProps) {
  return (
    <Canvas
      frameloop={!props.running ? "never" : props.still ? "demand" : "always"}
      dpr={[1, 1.5]}
      gl={{ antialias: true, alpha: true, powerPreference: "high-performance" }}
      camera={{ near: 0.1, far: 20 }}
      onCreated={props.onReady}
      aria-hidden="true"
    >
      <Turntable {...props} />
      <Ground floor={props.shape.floor} />
      <Walls shape={props.shape} />
      <Road {...props} />
      <StartLine shape={props.shape} />
    </Canvas>
  );
}

function Turntable({ yawRef, heldRef, still }: SceneProps) {
  const { size, invalidate } = useThree();
  const last = useRef(NaN);
  useEffect(() => {
    // When nothing moves by itself, only draw again after the reader turned it.
    if (!still) return;
    const timer = setInterval(() => {
      if (yawRef.current !== last.current) invalidate();
    }, 33);
    return () => clearInterval(timer);
  }, [still, yawRef, invalidate]);
  useFrame(({ camera: lens }, delta) => {
    if (!still && !heldRef.current)
      yawRef.current += Math.min(delta, 0.1) * TURN * Math.PI * 2;
    last.current = yawRef.current;
    const { eye, fov } = camera(yawRef.current, size.width / size.height);
    const view = lens as PerspectiveCamera;
    view.position.set(...eye);
    view.lookAt(0, 0, 0);
    if (view.fov !== fov) {
      view.fov = fov;
      view.updateProjectionMatrix();
    }
  });
  return null;
}

function Road({ shape, time, lapTime, colour, still }: SceneProps) {
  const mesh = useRef<Mesh>(null);
  const car = useRef<Mesh>(null);
  const clock = useRef(0);
  const n = shape.points.length;
  const made = useMemo(() => roadGeometry(shape), [shape]);
  const tint = useMemo(() => new Color(colour), [colour]);

  useFrame((_, delta) => {
    if (still || !mesh.current || !car.current) return;
    clock.current += (Math.min(delta, 0.1) * FASTER) / lapTime;
    const at = stationAt(time, clock.current % 1);
    const colours = mesh.current.geometry.getAttribute(
      "color",
    ) as BufferAttribute;
    const array = colours.array as Float32Array;
    for (let i = 0; i < n; i++) {
      const behind = (at - i + n) % n;
      const lit = behind < TRAIL ? (1 - behind / TRAIL) ** 1.6 : 0;
      const base = 0.66 + shape.relief[i]! * 0.34;
      for (const v of [i * 8, i * 8 + 4]) {
        array[v] = chalk.r * base * (1 - lit) + tint.r * lit;
        array[v + 1] = chalk.g * base * (1 - lit) + tint.g * lit;
        array[v + 2] = chalk.b * base * (1 - lit) + tint.b * lit;
      }
    }
    colours.needsUpdate = true;
    const from = shape.points[Math.floor(at) % n]!;
    const to = shape.points[(Math.floor(at) + 1) % n]!;
    const part = at % 1;
    car.current.position.set(
      from[0] + (to[0] - from[0]) * part,
      from[1] + (to[1] - from[1]) * part + 0.018,
      from[2] + (to[2] - from[2]) * part,
    );
  });

  return (
    <>
      <mesh ref={mesh} geometry={made}>
        <meshBasicMaterial vertexColors side={DoubleSide} />
      </mesh>
      {!still && (
        <mesh ref={car}>
          <sphereGeometry args={[0.024, 20, 14]} />
          <meshBasicMaterial color={colour} />
        </mesh>
      )}
    </>
  );
}
