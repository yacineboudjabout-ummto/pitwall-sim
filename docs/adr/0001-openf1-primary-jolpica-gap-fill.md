# 0001: OpenF1 is the primary source, Jolpica fills gaps

Status: accepted, 2026-12-24

## Context

OpenF1 is the only free source we checked that has tyre compounds. It covers every race
since 2023, but has holes: no pit rows for the first six races of 2023, and laps 2 to 24
of Miami 2025 are missing. Jolpica has lap times and pit stops but no compounds. FastF1
now needs a paid F1TV subscription for most data.

## Options

1. **OpenF1 only.** Simplest. Loses Miami 2025 and has no pit data for early 2023.
2. **OpenF1 plus Jolpica, merged per table, with the source recorded.** Fills both holes.
   Adds merge logic and a second rate limit.
3. **FastF1 first.** Richest data, but breaks the rule that the app works without an account.

## Decision

Option 2. Each normalized row carries a `source` column. A merge happens only when the
quality check finds a gap, and the quality report says so. If Jolpica cannot be reached,
the race loads with a visible "incomplete" status. It is never silently patched.

## Consequences

- FastF1 stays an optional adapter behind the same interface.
- Two sources can disagree. For Abu Dhabi 2024, OpenF1 has 1037 lap rows and Jolpica 1033.
  The extra four are unfinished laps. The official result decides lap counts, and the quality
  report records differences in lap times.
- Jolpica is also a referee. When OpenF1 contradicts itself about a stop lap, the version that
  Jolpica confirms wins. This needs two sources against one, never Jolpica alone.
