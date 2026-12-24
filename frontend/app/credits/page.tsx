"use client";

import type { Photo } from "@/lib/api";
import { usePhotos } from "@/lib/media";
import { Panel } from "@/components/ui";

const KINDS = {
  driver: "Drivers",
  car: "Cars",
  circuit: "Circuits",
} as const;

export default function Credits() {
  const photos = usePhotos();
  return (
    <div className="flex flex-col gap-10 pt-8">
      <div className="flex flex-col gap-4">
        <h1 className="title text-[clamp(3rem,7vw,6rem)]">Photo credits</h1>
        <p className="max-w-prose text-mist">
          Every photograph comes from Wikimedia Commons, under a licence that
          allows reuse. They are shown smaller than the originals, and faces are
          cropped. Resized copies stay under the licence of the original.
        </p>
      </div>
      {photos.loaded && !photos.all.length && (
        <p>
          No photograph is stored here. Get them from the first page, or with{" "}
          <code>uv run pitwall media fetch</code>.
        </p>
      )}
      {(Object.keys(KINDS) as Photo["kind"][]).map((kind) => {
        const own = photos.all.filter((p) => p.kind === kind);
        return (
          own.length > 0 && (
            <Panel key={kind} title={KINDS[kind]}>
              <ul className="grid gap-x-8 md:grid-cols-2 xl:grid-cols-3">
                {own.map((p) => (
                  <li
                    key={p.key}
                    className="flex items-center gap-3 border-t border-rail py-2"
                  >
                    {/* eslint-disable-next-line @next/next/no-img-element -- files of the static export */}
                    <img
                      src={p.small}
                      alt=""
                      loading="lazy"
                      className="h-14 w-20 shrink-0 bg-wall object-cover"
                    />
                    <span className="min-w-0 text-sm">
                      <a
                        href={p.page}
                        className="block truncate text-base font-bold underline decoration-edge underline-offset-4 hover:decoration-chalk"
                      >
                        {p.shows}
                      </a>
                      <span className="block text-mist">
                        {p.author},{" "}
                        {p.licence_url ? (
                          <a
                            href={p.licence_url}
                            className="underline underline-offset-2 hover:text-chalk"
                          >
                            {p.licence}
                          </a>
                        ) : (
                          p.licence
                        )}
                      </span>
                    </span>
                  </li>
                ))}
              </ul>
            </Panel>
          )
        );
      })}
      <Panel title="Also used">
        <p className="max-w-prose text-mist">
          Typefaces: Sofia Sans and Sofia Sans Extra Condensed, under the SIL
          Open Font License. The circuits, cars and tyres in 3D are drawn by
          this project.
        </p>
      </Panel>
    </div>
  );
}
