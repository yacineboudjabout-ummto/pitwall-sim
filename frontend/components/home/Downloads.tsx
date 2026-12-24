"use client";

import { useState } from "react";
import { api, type Job, type RaceSummary } from "@/lib/api";
import { useJob } from "@/lib/hooks";
import { refreshPhotos, usePhotos } from "@/lib/media";
import { Button, Trouble, Working } from "@/components/ui";

const SEASONS = [2026, 2025, 2024, 2023];

/** Real races, and what makes them look real. Shown only while something is missing. */
export function Downloads({
  races,
  onDone,
}: {
  races: RaceSummary[];
  onDone: () => void;
}) {
  const missing = SEASONS.filter((s) => !races.some((r) => r.season === s));
  const flat = races.filter((r) => !r.has_track).length;
  const photos = usePhotos();
  const real = races.some((r) => !r.is_synthetic);
  const unseen = real ? photos.missing : 0;
  if (!missing.length && !flat && !unseen) return null;
  return (
    <section className="flex flex-col gap-8 border-t border-rail pt-8">
      {missing.length > 0 && (
        <Offer
          title="Get real races"
          text="Free from OpenF1, without an account. The engine only learns from earlier races, so also get the season before the one you want to study."
          choices={missing.map((s) => ({
            key: `fetch${s}`,
            label: `Download ${s}`,
            start: () => api.fetchSeason(s),
          }))}
          onDone={onDone}
        />
      )}
      {unseen > 0 && (
        <Offer
          title="Get the photographs"
          text={`${unseen} pictures of drivers, cars and circuits, from Wikimedia Commons, under free licences. About 40 MB to download, two to three minutes.`}
          choices={[
            {
              key: `photos${unseen}`,
              label: "Download photographs",
              start: () => api.fetchMedia("photos"),
            },
          ]}
          onDone={() => {
            refreshPhotos();
            onDone();
          }}
        />
      )}
      {flat > 0 && (
        <Offer
          title="Get the circuits"
          text={`${flat} stored races have no circuit shape yet. Each one is measured from a single lap in OpenF1, with one small request.`}
          choices={[
            {
              key: `media${flat}`,
              label: "Download circuits",
              start: () => api.fetchMedia("circuits"),
            },
          ]}
          onDone={onDone}
        />
      )}
    </section>
  );
}

interface Choice {
  key: string;
  label: string;
  start: () => Promise<Job>;
}

function Offer({
  title,
  text,
  choices,
  onDone,
}: {
  title: string;
  text: string;
  choices: Choice[];
  onDone: () => void;
}) {
  const [running, setRunning] = useState<Choice>();
  return (
    <div className="flex flex-col items-start gap-3">
      <h2 className="title text-4xl">{title}</h2>
      <p className="max-w-prose text-mist">{text}</p>
      {running ? (
        <Running key={running.key} choice={running} onDone={onDone} />
      ) : (
        <div className="flex flex-wrap gap-2">
          {choices.map((c) => (
            <Button key={c.key} onClick={() => setRunning(c)}>
              {c.label}
            </Button>
          ))}
        </div>
      )}
    </div>
  );
}

function Running({ choice, onDone }: { choice: Choice; onDone: () => void }) {
  const job = useJob<null>(choice.key, choice.start);
  if (job.state === "error")
    return (
      <div className="flex flex-col items-start gap-3">
        <Trouble problem={job.problem} retry={job.retry} />
        <Button onClick={onDone}>Show what is stored</Button>
      </div>
    );
  if (job.state === "loading")
    return <Working job={job.job} what={choice.label} />;
  return (
    <div role="status" className="flex items-center gap-4">
      Everything is stored.
      <Button kind="main" onClick={onDone}>
        Show it
      </Button>
    </div>
  );
}
