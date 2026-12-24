import type { Photo } from "@/lib/api";

/** Author and licence, wherever a photograph is shown large. */
export function Credit({ photo, what }: { photo: Photo; what?: string }) {
  return (
    <p className="text-xs text-mist">
      {what ?? "Photo"}:{" "}
      <a
        href={photo.page}
        className="underline decoration-edge underline-offset-2 hover:text-chalk"
      >
        {photo.author}
      </a>
      , {photo.licence}
    </p>
  );
}
