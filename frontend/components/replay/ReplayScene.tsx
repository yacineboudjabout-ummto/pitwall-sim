"use client";

import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef, type RefObject } from "react";
import {
  BoxGeometry,
  CanvasTexture,
  Color,
  CylinderGeometry,
  DoubleSide,
  type InstancedMesh,
  Object3D,
  type PerspectiveCamera,
  type Sprite,
  SRGBColorSpace,
  Vector3,
} from "three";
import { mergeGeometries } from "three/addons/utils/BufferGeometryUtils.js";
import { MOTION, ON_TYRE, THEME } from "@/lib/theme";
import { placeAt, type Clockwork } from "@/lib/timing";
import { camera, type Shape } from "@/lib/track";
import {
  Ground,
  roadGeometry,
  StartLine,
  Walls,
} from "@/components/track/parts";

export type View = "orbit" | "follow" | "top";

export interface ReplaySceneProps {
  shape: Shape;
  work: Clockwork;
  clockRef: RefObject<number>;
  colours: Map<string, string>;
  selected: string;
  view: View;
  yawRef: RefObject<number>;
  /** Changes when a still scene has to be drawn again. */
  stamp: string;
  still: boolean;
  running: boolean;
  onReady: () => void;
}

export default function ReplayScene(props: ReplaySceneProps) {
  return (
    <Canvas
      frameloop={!props.running ? "never" : props.still ? "demand" : "always"}
      dpr={[1, 1.5]}
      gl={{ antialias: true, alpha: true, powerPreference: "high-performance" }}
      camera={{ near: 0.01, far: 20 }}
      onCreated={props.onReady}
      aria-hidden="true"
    >
      <ambientLight intensity={1.6} />
      <directionalLight position={[2, 4, 1]} intensity={2.4} />
      <Lens {...props} />
      <Ground floor={props.shape.floor} />
      <Walls shape={props.shape} />
      <Road shape={props.shape} />
      <StartLine shape={props.shape} />
      <Cars {...props} />
    </Canvas>
  );
}

function Road({ shape }: { shape: Shape }) {
  const made = useMemo(() => roadGeometry(shape), [shape]);
  return (
    <mesh geometry={made}>
      <meshBasicMaterial vertexColors side={DoubleSide} color={THEME.edge} />
    </mesh>
  );
}

/** Position and direction on the road. A car in the pit lane is drawn beside it. */
function onRoad(
  shape: Shape,
  spot: number,
  aside: number,
  at: Vector3,
  ahead: Vector3,
) {
  const n = shape.points.length;
  const exact = (((spot % 1) + 1) % 1) * n;
  const low = Math.floor(exact) % n;
  const next = (low + 1) % n;
  const part = exact % 1;
  const [a, b] = [shape.points[low]!, shape.points[next]!];
  const [s, t] = [shape.side[low]!, shape.side[next]!];
  at.set(
    a[0] + (b[0] - a[0]) * part + (s[0] + (t[0] - s[0]) * part) * aside,
    a[1] + (b[1] - a[1]) * part,
    a[2] + (b[2] - a[2]) * part + (s[1] + (t[1] - s[1]) * part) * aside,
  );
  ahead.set(b[0] - a[0], b[1] - a[1], b[2] - a[2]).normalize();
}

const eye = new Vector3();
const look = new Vector3();
const spotNow = new Vector3();
const heading = new Vector3();

function Lens(props: ReplaySceneProps) {
  const { shape, work, clockRef, selected, view, yawRef, still, stamp } = props;
  const { size, invalidate } = useThree();
  // Where the camera stood when the view was changed, and how far it has come since.
  const glide = useRef({
    view,
    part: 1,
    eye: new Vector3(),
    look: new Vector3(),
    fov: 40,
  });
  const target = useRef(new Vector3());
  useEffect(() => {
    invalidate();
  }, [invalidate, stamp, view, selected]);

  useFrame(({ camera: lens }, delta) => {
    const own = lens as PerspectiveCamera;
    const chosen = work.cars.find((c) => c.code === selected);
    const place = chosen && placeAt(work, chosen, clockRef.current);
    let fov: number;
    if (view === "follow" && place && place.state !== "done") {
      onRoad(shape, place.spot, 0, spotNow, heading);
      eye.copy(spotNow).addScaledVector(heading, -0.34);
      eye.y += 0.17;
      look.copy(spotNow).addScaledVector(heading, 0.16);
      fov = 46;
    } else {
      const from = camera(
        yawRef.current,
        size.width / size.height,
        view === "top" ? 1.52 : undefined,
      );
      eye.set(...from.eye);
      look.set(0, 0, 0);
      fov = from.fov * (view === "top" ? 1.42 : 1);
    }
    // Changing the view glides. With reduced motion it cuts.
    const g = glide.current;
    if (g.view !== view) {
      g.view = view;
      g.part = still ? 1 : 0;
      g.eye.copy(own.position);
      g.look.copy(target.current);
      g.fov = own.fov;
    }
    g.part = Math.min(1, g.part + (delta * 1000) / MOTION.scene);
    const ease = g.part * g.part * (3 - 2 * g.part);
    own.position.lerpVectors(g.eye, eye, ease);
    target.current.lerpVectors(g.look, look, ease);
    own.fov = g.fov + (fov - g.fov) * ease;
    own.updateProjectionMatrix();
    own.lookAt(target.current);
  });
  return null;
}

/** An open-wheel car in a few shapes. It is a marker, drawn many times larger than life. */
function shapesOfCar() {
  const box = (
    w: number,
    h: number,
    d: number,
    x: number,
    y: number,
    z: number,
  ) => new BoxGeometry(w, h, d).translate(x, y, z);
  const body = mergeGeometries([
    box(0.13, 0.09, 0.62, 0, 0.09, 0.02),
    box(0.3, 0.09, 0.32, 0, 0.09, -0.08),
    box(0.07, 0.06, 0.34, 0, 0.08, 0.42),
    box(0.42, 0.025, 0.1, 0, 0.05, 0.56),
    box(0.36, 0.025, 0.09, 0, 0.23, -0.46),
    box(0.02, 0.14, 0.1, 0.18, 0.17, -0.46),
    box(0.02, 0.14, 0.1, -0.18, 0.17, -0.46),
    box(0.06, 0.1, 0.22, 0, 0.17, -0.12),
  ]);
  const wheel = (x: number, z: number, r: number) =>
    new CylinderGeometry(r, r, 0.1, 14).rotateZ(Math.PI / 2).translate(x, r, z);
  const wheels = mergeGeometries([
    wheel(0.2, 0.34, 0.085),
    wheel(-0.2, 0.34, 0.085),
    wheel(0.2, -0.34, 0.095),
    wheel(-0.2, -0.34, 0.095),
  ]);
  return { body, wheels };
}

function label(code: string, colour: string, mine: boolean): CanvasTexture {
  const canvas = document.createElement("canvas");
  [canvas.width, canvas.height] = [160, 64];
  const ink = canvas.getContext("2d")!;
  ink.fillStyle = mine ? THEME.chalk : THEME.wall;
  ink.fillRect(0, 0, 160, 64);
  ink.fillStyle = colour;
  ink.fillRect(0, 0, 14, 64);
  ink.fillStyle = mine ? ON_TYRE : THEME.chalk;
  ink.font =
    'italic 900 58px "Sofia Sans Extra Condensed Variable", sans-serif';
  ink.textAlign = "center";
  ink.textBaseline = "middle";
  ink.fillText(code, 84, 36);
  const made = new CanvasTexture(canvas);
  made.colorSpace = SRGBColorSpace;
  return made;
}

const dummy = new Object3D();
const forward = new Vector3();
const position = new Vector3();
const goal = new Vector3();

function Cars(props: ReplaySceneProps) {
  const { shape, work, clockRef, colours, selected, view } = props;
  const bodies = useRef<InstancedMesh>(null);
  const wheels = useRef<InstancedMesh>(null);
  const tags = useRef<(Sprite | null)[]>([]);
  const made = useMemo(() => shapesOfCar(), []);
  const count = work.cars.length;
  const textures = useMemo(
    () =>
      work.cars.map((c) =>
        label(c.code, colours.get(c.code)!, c.code === selected),
      ),
    [work, colours, selected],
  );
  useEffect(() => () => textures.forEach((t) => t.dispose()), [textures]);
  useEffect(() => {
    const mesh = bodies.current;
    if (!mesh) return;
    work.cars.forEach((c, i) =>
      mesh.setColorAt(i, new Color(colours.get(c.code))),
    );
    mesh.instanceColor!.needsUpdate = true;
  }, [work, colours]);

  useFrame(({ camera: lens }) => {
    if (!bodies.current || !wheels.current) return;
    work.cars.forEach((car, i) => {
      const place = placeAt(work, car, clockRef.current);
      const tag = tags.current[i];
      const gone = place.state === "done";
      const mine = car.code === selected;
      onRoad(shape, place.spot, place.inPit ? 0.045 : 0, position, forward);
      const size = gone ? 0 : view === "follow" ? 0.07 : mine ? 0.12 : 0.085;
      dummy.position.copy(position);
      dummy.position.y += 0.004;
      dummy.scale.setScalar(size);
      dummy.lookAt(goal.copy(dummy.position).add(forward));
      dummy.updateMatrix();
      bodies.current!.setMatrixAt(i, dummy.matrix);
      wheels.current!.setMatrixAt(i, dummy.matrix);
      if (!tag) return;
      tag.visible = !gone && (view !== "follow" || !mine);
      const far = lens.position.distanceTo(position);
      const wide = far * (view === "follow" ? 0.06 : mine ? 0.04 : 0.026);
      tag.scale.set(wide, wide * 0.4, 1);
      tag.position.copy(position);
      // Three heights, so that names stay apart in a queue.
      const floor = mine || view === "follow" ? 0 : (i % 3) * wide * 0.44;
      tag.position.y += wide * 0.32 + size * 0.45 + floor;
      tag.renderOrder = mine ? 2 : 1;
    });
    bodies.current.instanceMatrix.needsUpdate = true;
    wheels.current.instanceMatrix.needsUpdate = true;
  });

  return (
    <>
      <instancedMesh
        key={`b${count}`}
        ref={bodies}
        args={[made.body, undefined, count]}
        frustumCulled={false}
      >
        <meshLambertMaterial />
      </instancedMesh>
      <instancedMesh
        key={`w${count}`}
        ref={wheels}
        args={[made.wheels, undefined, count]}
        frustumCulled={false}
      >
        <meshLambertMaterial color={THEME.wall} />
      </instancedMesh>
      {work.cars.map((c, i) => (
        <sprite
          key={c.code}
          ref={(node) => {
            tags.current[i] = node;
          }}
        >
          <spriteMaterial
            map={textures[i]}
            depthTest={false}
            transparent
            toneMapped={false}
          />
        </sprite>
      ))}
    </>
  );
}
