"use client";

import { useEffect, useState } from "react";
import type { Compound, Driver } from "@/lib/api";
import { COMPOUNDS, percent } from "@/lib/format";
import { useStill } from "@/lib/motion";
import { teamColour, THEME } from "@/lib/theme";
import { Button } from "@/components/ui";

const STEP_MS = 1500;
/** Tries drawn as small marks, so that a chance can be counted. */
const TRIES = 20;

interface Spot {
  x: number;
  pit: boolean;
}

/**
 * The best undercut, told in four steps. The laps, the tyres and the chance are those the engine
 * returned. The distances are drawn to be read and are not computed.
 */
export function Duel({
  behind,
  ahead,
  lap,
  gap,
  chance,
  together,
  tyre,
}: {
  behind: Driver;
  ahead: Driver;
  lap: number;
  gap: number;
  chance: number;
  together: number;
  tyre: Compound;
}) {
  const still = useStill();
  const [step, setStep] = useState(0);
  const shown = still ? 3 : step;
  useEffect(() => {
    if (still || step >= 3) return;
    const timer = setTimeout(() => setStep(step + 1), STEP_MS);
    return () => clearTimeout(timer);
  }, [still, step]);

  const wins = chance >= 0.5;
  const reach = 14 + Math.min(gap, 4) * 5;
  const places: { text: string; behind: Spot; ahead: Spot }[] = [
    {
      text: `Before the stops, ${ahead.code} leads ${behind.code} by ${gap.toFixed(1)} s.`,
      behind: { x: 46, pit: false },
      ahead: { x: 46 + reach, pit: false },
    },
    {
      text: `Lap ${lap}: ${behind.code} stops first, for ${COMPOUNDS[tyre].name.toLowerCase()} tyres. ${ahead.code} stays out on old ones.`,
      behind: { x: 30, pit: true },
      ahead: { x: 78, pit: false },
    },
    {
      text: `Lap ${lap + 1}: ${ahead.code} stops. ${behind.code} is on its out-lap, on fresh tyres.`,
      behind: { x: 52, pit: false },
      ahead: { x: 60, pit: true },
    },
    {
      text: `After both stops, ${wins ? behind.code : ahead.code} is more often ahead: ${behind.code} in ${percent(chance)} of the simulations.`,
      behind: { x: wins ? 80 : 60, pit: false },
      ahead: { x: wins ? 60 : 80, pit: false },
    },
  ];
  const now = places[shown]!;
  const won = Math.round(chance * TRIES);

  return (
    <div
      data-testid="duel"
      data-step={shown}
      className="flex max-w-5xl flex-col gap-4"
    >
      <div className="carbon relative overflow-hidden" aria-hidden="true">
        <svg viewBox="0 0 100 25" className="block w-full">
          {/* The pit lane leaves the road and joins it again, so it is drawn beneath it. */}
          <path
            d="M-2 9C8 9 9 20.5 18 20.5H72C81 20.5 82 9 92 9"
            fill="none"
            stroke={THEME.wall}
            strokeWidth={4.4}
          />
          <rect y={4} width={100} height={9} fill={THEME.rail} />
          <path d="M0 4H100" stroke={THEME.edge} strokeWidth={0.2} />
          <path
            d="M0 13H100"
            stroke={THEME.edge}
            strokeWidth={0.2}
            strokeDasharray="1.6 1.2"
          />
          <text x={41} y={24.6} fontSize={1.9} fill={THEME.mist}>
            Pit lane
          </text>
          <Car driver={ahead} spot={now.ahead} />
          <Car driver={behind} spot={now.behind} mine />
        </svg>
      </div>
      <div className="flex flex-wrap items-start justify-between gap-x-8 gap-y-3">
        <ol className="flex max-w-prose flex-col gap-1">
          {places.map((p, i) => (
            <li
              key={i}
              className={`transition-colors duration-(--quick) ${i === shown ? "font-bold" : "text-mist"}`}
            >
              {p.text}
            </li>
          ))}
        </ol>
        <div className="flex flex-col items-start gap-3">
          <div>
            <p className="pb-1.5 text-sm text-mist">
              Of {TRIES} tries, {behind.code} comes out ahead in about{" "}
              <strong className="text-call">{won}</strong>. Stopping on the same
              lap: {Math.round(together * TRIES)}.
            </p>
            <div aria-hidden="true" className="flex gap-1">
              {Array.from({ length: TRIES }, (_, i) => (
                <span
                  key={i}
                  className={`h-6 w-2.5 -skew-x-12 transition-colors duration-(--move) ${i < won && shown === 3 ? "bg-call" : "bg-rail"}`}
                  style={{ transitionDelay: `${i * 18}ms` }}
                />
              ))}
            </div>
          </div>
          {!still && (
            <Button onClick={() => setStep(0)} disabled={step < 3}>
              Show it again
            </Button>
          )}
        </div>
      </div>
      <p className="text-sm text-mist">
        Distances are drawn to be read and are not computed.
      </p>
    </div>
  );
}

function Car({
  driver,
  spot,
  mine = false,
}: {
  driver: Driver;
  spot: Spot;
  mine?: boolean;
}) {
  return (
    <g
      className="transition-transform duration-(--scene) ease-move"
      style={{
        transform: `translate(${spot.x}px, ${spot.pit ? 20.5 : 8.5}px)`,
      }}
    >
      <g fill={THEME.wall}>
        {[-3.4, 2.1].flatMap((x) =>
          [-1.95, 1.05].map((y) => (
            <rect
              key={`${x}${y}`}
              x={x}
              y={y}
              width={1.7}
              height={0.9}
              rx={0.2}
            />
          )),
        )}
      </g>
      <path
        d="M-4.6 -1.3H-3.9V-0.5C-2 -1.5 0 -1.3 1 -0.55L4.2 -0.3V-1.6H4.9V1.6H4.2V0.3L1 0.55C0 1.3 -2 1.5 -3.9 0.5V1.3H-4.6Z"
        fill={teamColour(driver)}
      />
      <circle cx={-0.4} r={0.5} fill={THEME.tarmac} />
      <g transform="translate(0 -3.1)">
        <rect
          x={-2.6}
          y={-1.5}
          width={5.2}
          height={2.2}
          fill={mine ? THEME.chalk : THEME.wall}
        />
        <text
          y={0.2}
          textAnchor="middle"
          fontSize={1.9}
          fontWeight={800}
          fill={mine ? THEME.tarmac : THEME.chalk}
        >
          {driver.code}
        </text>
      </g>
    </g>
  );
}
