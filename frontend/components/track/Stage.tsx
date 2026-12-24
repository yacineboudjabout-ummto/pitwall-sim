"use client";

import { Component, type ReactNode } from "react";

/** A failing scene must never take the page with it: the drawing below stays. */
class Quiet extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    return this.state.failed ? null : this.props.children;
  }
}

/** A drawing, and the 3D scene that fades in over it once it is ready. */
export function Stage({
  drawing,
  scene,
  ready,
}: {
  drawing: ReactNode;
  /** Left out where there is no WebGL. */
  scene: ReactNode;
  ready: boolean;
}) {
  return (
    <>
      <div
        className={`absolute inset-0 transition-opacity duration-(--move) ${ready ? "opacity-0" : ""}`}
      >
        {drawing}
      </div>
      {scene && (
        <div
          className={`absolute inset-0 transition-opacity duration-(--move) ${ready ? "" : "opacity-0"}`}
        >
          <Quiet>{scene}</Quiet>
        </div>
      )}
    </>
  );
}
