import type { AnyCompound } from "@/lib/api";
import type { Row } from "@/lib/timing";
import { Tyre } from "@/components/ui";

const HEIGHT = 27;

export interface TowerRow extends Row {
  colour: string;
  compound?: AnyCompound;
}

function gapText(row: TowerRow, index: number): string {
  if (row.out) return "Out";
  if (row.place.inPit) return "In pit";
  if (index === 0) return row.place.state === "done" ? "Winner" : "Leader";
  if (row.lapsDown > 0)
    return `${row.lapsDown} lap${row.lapsDown > 1 ? "s" : ""}`;
  return row.gap === null ? "" : `+${Math.max(0, row.gap).toFixed(1)}`;
}

/** The order on the road. A row glides to its new place, so that a pass can be seen. */
export function Tower({
  rows,
  selected,
  onSelect,
}: {
  rows: TowerRow[];
  selected: string;
  onSelect: (code: string) => void;
}) {
  const place = new Map(rows.map((r, i) => [r.code, i]));
  // The list keeps its order in the page and only moves on screen: a focused row stays focused.
  const steady = [...rows].sort((a, b) => a.code.localeCompare(b.code));
  return (
    <ul
      aria-label="Order on track"
      className="relative"
      style={{ height: rows.length * HEIGHT }}
    >
      {steady.map((row) => {
        const index = place.get(row.code)!;
        const text = gapText(row, index);
        return (
          <li
            key={row.code}
            className="absolute inset-x-0 transition-transform duration-(--move) ease-move"
            style={{
              height: HEIGHT,
              transform: `translateY(${index * HEIGHT}px)`,
            }}
          >
            <button
              type="button"
              onClick={() => onSelect(row.code)}
              aria-current={row.code === selected || undefined}
              className="flex size-full cursor-pointer items-center gap-2 border-b border-tarmac bg-wall pr-2 text-left hover:bg-rail aria-[current]:bg-chalk aria-[current]:text-tarmac"
            >
              <span className="w-7 text-right font-bold">
                {row.out ? "" : index + 1}
              </span>{" "}
              <span className="h-4 w-1" style={{ background: row.colour }} />
              <span className="title text-xl">{row.code}</span>{" "}
              <span className="ml-auto text-sm">{text}</span>{" "}
              <span className="w-4">
                {row.compound && !row.out && (
                  <Tyre compound={row.compound} size={16} />
                )}
              </span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}
