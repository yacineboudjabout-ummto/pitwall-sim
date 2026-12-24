import type { Call } from "@/lib/api";
import { plain } from "@/lib/format";
import type { Loaded } from "@/lib/hooks";
import { Trouble, Tyre, Working } from "@/components/ui";

/** What the engine would say on this lap, from what was known when it began. */
export function EngineCall({
  driver,
  lap,
  laps,
  out,
  asked,
  call,
}: {
  driver: string;
  lap: number;
  laps: number;
  out: boolean;
  asked: boolean;
  call: Loaded<Call> & { retry: () => void };
}) {
  return (
    <section
      aria-live="polite"
      aria-label="The engine's call"
      className="flex flex-col gap-3 border-l-4 border-call bg-wall p-4"
    >
      <h3 className="font-bold">
        Box or stay out? {driver}, lap {lap}
      </h3>
      {out ? (
        <p>{driver} is out of the race.</p>
      ) : !asked ? (
        <p className="text-mist">
          {lap >= laps
            ? "No call on the last lap."
            : "The engine makes its first call on lap 2."}
        </p>
      ) : call.state === "loading" ? (
        <Working what={`Asking the engine about lap ${lap}`} />
      ) : call.state === "error" ? (
        <Trouble problem={call.problem} retry={call.retry} />
      ) : (
        <>
          <p
            data-testid="call"
            className="title flex items-center gap-3 text-6xl text-call"
          >
            {call.data.call[0]!.toUpperCase() + call.data.call.slice(1)}
            {call.data.call === "box now" && call.data.next_compound && (
              <Tyre compound={call.data.next_compound} size={36} />
            )}
          </p>
          {call.data.next_stop && call.data.call !== "box now" && (
            <p>
              Next stop around lap {call.data.next_stop}, for{" "}
              {call.data.next_compound?.toLowerCase()} tyres.
            </p>
          )}
          <p>
            {driver}’s team{" "}
            {call.data.team_stopped ? (
              <strong>stopped at the end of this lap.</strong>
            ) : (
              "stayed out."
            )}
          </p>
          <ul className="flex list-disc flex-col gap-1 pl-5 text-sm text-mist">
            {call.data.reasons.map((r) => (
              <li key={r}>{plain(r)}</li>
            ))}
          </ul>
        </>
      )}
      <p className="mt-auto text-sm text-mist">
        The engine sees only what was known when this lap began.
      </p>
    </section>
  );
}
