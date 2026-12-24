"use client";

import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import {
  CanvasTexture,
  DoubleSide,
  type Group,
  LatheGeometry,
  type MeshStandardMaterial,
  RepeatWrapping,
  SRGBColorSpace,
  Vector2,
} from "three";
import { RUBBER, THEME } from "@/lib/theme";

export interface TyreLook {
  colour: string;
  worn: number;
}

/** Tyres side by side, one per compound. All share one canvas, which costs less than three. */
export default function TyreScene({
  tyres,
  still,
  running,
  onReady,
}: {
  tyres: TyreLook[];
  still: boolean;
  running: boolean;
  onReady: () => void;
}) {
  return (
    <Canvas
      frameloop={!running ? "never" : still ? "demand" : "always"}
      dpr={[1, 1.5]}
      gl={{ antialias: true, alpha: true }}
      camera={{ position: [0, 0.5, 9], fov: 20 }}
      onCreated={onReady}
      aria-hidden="true"
    >
      <ambientLight intensity={0.9} />
      <directionalLight position={[3, 5, 6]} intensity={3.2} />
      <directionalLight position={[-6, 1, 2]} intensity={1.6} />
      <pointLight position={[0, -2, 4]} intensity={6} />
      {tyres.map((t, i) => (
        <Tyre
          key={t.colour}
          {...t}
          index={i}
          count={tyres.length}
          still={still}
        />
      ))}
    </Canvas>
  );
}

const SEGMENTS = 96;
const HALF = 0.42;

/** The outline of half a tyre, turned round its axle. The tread is a part of its own. */
function shoulders() {
  const side = (way: number) =>
    [
      [0.6, 0.36],
      [0.66, 0.42],
      [0.78, 0.45],
      [0.9, 0.44],
      [0.965, 0.4],
      [0.985, 0.36],
    ].map(([r, x]) => new Vector2(r, x! * way));
  return [side(1), side(-1)].map((p) => new LatheGeometry(p, SEGMENTS));
}

/** Grain and scars across the tread. The same every time: it is a drawing and no measurement. */
function treadTexture(): CanvasTexture {
  const canvas = document.createElement("canvas");
  [canvas.width, canvas.height] = [1024, 128];
  const ink = canvas.getContext("2d")!;
  ink.fillStyle = "black";
  ink.fillRect(0, 0, 1024, 128);
  let seed = 7;
  const next = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  for (let i = 0; i < 2600; i++) {
    ink.fillStyle = `rgba(255,255,255,${(0.05 + next() * 0.3).toFixed(2)})`;
    ink.fillRect(next() * 1024, next() * 128, 1 + next() * 5, 4 + next() * 22);
  }
  const made = new CanvasTexture(canvas);
  made.wrapS = RepeatWrapping;
  made.colorSpace = SRGBColorSpace;
  return made;
}

function Tyre({
  colour,
  worn,
  index,
  count,
  still,
}: TyreLook & { index: number; count: number; still: boolean }) {
  const { viewport, invalidate } = useThree();
  const wheel = useRef<Group>(null);
  const tread = useRef<Group>(null);
  const rubber = useRef<MeshStandardMaterial>(null);
  const shown = useRef(worn);
  const sides = useMemo(() => shoulders(), []);
  const grain = useMemo(() => treadTexture(), []);
  useEffect(() => () => grain.dispose(), [grain]);
  useEffect(() => {
    invalidate();
  }, [worn, invalidate]);

  const cell = viewport.width / count;
  const scale = Math.min(cell / 2.5, viewport.height / 2.3);

  useFrame((_, delta) => {
    if (!wheel.current || !tread.current || !rubber.current) return;
    if (!still) wheel.current.rotation.y += Math.min(delta, 0.1) * 0.7;
    shown.current = still
      ? worn
      : shown.current + (worn - shown.current) * (1 - Math.exp(-delta * 9));
    // The tread is a band that sinks towards the carcass as the fitted curve climbs.
    const depth = 1.055 - shown.current * 0.075;
    tread.current.scale.set(depth, 1, depth);
    rubber.current.emissiveIntensity = 0.06 + shown.current * 0.55;
    rubber.current.roughness = 0.55 + shown.current * 0.45;
  });

  const aside = (index - (count - 1) / 2) * cell;
  return (
    <group
      position={[aside, 0, 0]}
      scale={scale}
      // Turned towards the camera, so that all are seen from the same side.
      rotation={[0.1, -1.02 - Math.atan2(aside, 9), 0]}
    >
      <group rotation={[0, 0, Math.PI / 2]}>
        <group ref={wheel}>
          {sides.map((geometry, i) => (
            <mesh key={i} geometry={geometry}>
              <meshStandardMaterial
                color={RUBBER.wall}
                roughness={0.75}
                side={DoubleSide}
              />
            </mesh>
          ))}
          <group ref={tread}>
            <mesh>
              <cylinderGeometry
                args={[0.985, 0.985, HALF * 2 - 0.1, SEGMENTS, 1, true]}
              />
              <meshStandardMaterial
                ref={rubber}
                color={RUBBER.tread}
                emissive={RUBBER.grain}
                emissiveMap={grain}
                side={DoubleSide}
              />
            </mesh>
            {[1, -1].map((way) => (
              <mesh
                key={way}
                position={[0, way * (HALF - 0.05), 0]}
                rotation={[(-way * Math.PI) / 2, 0, 0]}
              >
                <ringGeometry args={[0.9, 0.985, SEGMENTS]} />
                <meshStandardMaterial
                  color={RUBBER.wall}
                  roughness={0.8}
                  side={DoubleSide}
                />
              </mesh>
            ))}
          </group>
          {/* The coloured band, broken in two places so that the turning can be seen. */}
          {[1, -1].map((way) =>
            [0, Math.PI].map((from) => (
              <mesh
                key={`${way}${from}`}
                position={[0, way * 0.462, 0]}
                rotation={[(-way * Math.PI) / 2, 0, 0]}
              >
                <ringGeometry
                  args={[0.72, 0.81, SEGMENTS, 1, from + 0.35, Math.PI - 0.7]}
                />
                <meshBasicMaterial
                  color={colour}
                  side={DoubleSide}
                  toneMapped={false}
                />
              </mesh>
            )),
          )}
          <mesh>
            <cylinderGeometry
              args={[0.61, 0.61, HALF * 1.9, SEGMENTS, 1, true]}
            />
            <meshStandardMaterial
              color={THEME.edge}
              metalness={0.8}
              roughness={0.35}
              side={DoubleSide}
            />
          </mesh>
          {Array.from({ length: 10 }, (_, i) => (
            <mesh
              key={i}
              rotation={[0, (i * Math.PI) / 5, 0]}
              position={[0, 0.28, 0]}
            >
              <boxGeometry args={[1.18, 0.05, 0.055]} />
              <meshStandardMaterial
                color={THEME.edge}
                metalness={0.7}
                roughness={0.4}
              />
            </mesh>
          ))}
          <mesh position={[0, 0.3, 0]}>
            <cylinderGeometry args={[0.13, 0.16, 0.12, 24]} />
            <meshStandardMaterial
              color={THEME.mist}
              metalness={0.6}
              roughness={0.3}
            />
          </mesh>
        </group>
      </group>
    </group>
  );
}
