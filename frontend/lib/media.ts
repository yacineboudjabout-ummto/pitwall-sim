"use client";

import { useSyncExternalStore } from "react";
import { api, type Photo } from "./api";

export interface Photos {
  get: (kind: Photo["kind"], key: string) => Photo | undefined;
  all: Photo[];
  /** Listed pictures that are not stored. 0 while that is not known. */
  missing: number;
  loaded: boolean;
}

const NONE: Photos = {
  get: () => undefined,
  all: [],
  missing: 0,
  loaded: false,
};
let photos = NONE;
let asked = false;
const listeners = new Set<() => void>();

/** Ask again, after a download. */
export function refreshPhotos() {
  asked = true;
  api.media().then(
    (media) => {
      const known = new Map(media.photos.map((p) => [`${p.kind}/${p.key}`, p]));
      photos = {
        get: (kind, key) => known.get(`${kind}/${key}`),
        all: media.photos,
        missing: media.missing,
        loaded: true,
      };
      listeners.forEach((tell) => tell());
    },
    () => {
      // Pictures are an extra. Every place that shows one is complete without it.
      asked = false;
    },
  );
}

function listen(tell: () => void) {
  listeners.add(tell);
  if (!asked) refreshPhotos();
  return () => listeners.delete(tell);
}

/** The stored photographs, shared by the whole page and asked for once. */
export const usePhotos = () =>
  useSyncExternalStore(
    listen,
    () => photos,
    () => NONE,
  );
