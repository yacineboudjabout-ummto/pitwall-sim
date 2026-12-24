"use client";

import dynamic from "next/dynamic";
import { useMemo, useRef, useState } from "react";
import type { Track } from "@/lib/api";
import { useOnScreen, useStill, useWebgl } from "@/lib/motion";
import { shapeOf } from "@/lib/track";
import { Stage } from "./Stage";
import { TrackDrawing } from "./TrackDrawing";
import { useTurn } from "./useTurn";

const TrackScene = dynamic(() => import("./TrackScene"), { ssr: false });
export const START_YAW = 0.5;

/**
 * A circuit that turns slowly while a car drives it. Drag it sideways or use the arrow keys to turn it
 * by hand. It fills its box, which must have a height.
 */
export function Circuit({
  track,
  name,
  colour,
}: {
  track: Track;
  name: string;
  /** Of the car that drove the lap. */
  colour: string;
}) {
  const box = useRef<HTMLDivElement>(null);
  const { yawRef, heldRef, turned, handle } = useTurn(START_YAW);
  const [ready, setReady] = useState(false);
  const [webgl, still, seen] = [useWebgl(), useStill(), useOnScreen(box)];
  const shape = useMemo(() => shapeOf(track), [track]);

  return (
    <div
      ref={box}
      {...handle}
      aria-label={`${name} in 3D. Turn it with the arrow keys`}
      data-testid="circuit"
      data-scene={ready ? "3d" : "drawing"}
      // Up and down still scroll the page on a phone.
      className="relative size-full cursor-grab touch-pan-y active:cursor-grabbing"
    >
      <Stage
        ready={ready}
        drawing={<TrackDrawing shape={shape} yaw={turned} />}
        scene={
          webgl && (
            <TrackScene
              shape={shape}
              time={track.time}
              lapTime={track.lap_time_s}
              colour={colour}
              yawRef={yawRef}
              heldRef={heldRef}
              still={still}
              running={seen}
              onReady={() => setReady(true)}
            />
          )
        }
      />
    </div>
  );
}
