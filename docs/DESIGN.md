# Design

The dashboard should feel like the pit wall during a broadcast: dark, quick, precise, with one thing
at a time asking for attention. It is our own design. No official logos or typefaces.

## Two rules that protect the charts

1. **Lilac is the engine's voice.** Everything the engine says is `call`. Nothing else is.
2. **Racing red is for the brand.** It marks the site's own name, navigation, heroes and main buttons.
   It never carries data and never sits inside a chart, where red means a soft tyre, a red flag or an
   error.

## Colour

One source: `frontend/lib/theme.ts`. The page, the SVG charts, Plotly and the 3D scenes all read it.

| Name | Value | Use | Contrast on the page |
|---|---|---|---|
| `tarmac` | `#0b0d11` | Page | |
| `wall` | `#141920` | Raised surface | |
| `rail` | `#262d38` | Lines, tracks of sliders | |
| `edge` | `#7a8596` | Borders of controls | 5.2 |
| `chalk` | `#f4f6f8` | Text | 18.0 |
| `mist` | `#aab4c2` | Quiet text | 9.3 |
| `call` | `#cbb4ff` | The engine | 10.7 |
| `race` | `#f2122f` | Brand, large shapes only | 4.5 |
| `race-deep` | `#d70f28` | Behind white text (5.3) | |
| `alarm` | `#ff9b8a` | Errors | 9.5 |

Team colours come from the data. Where one is too dark to read, `readable()` lightens it until it
reaches 4.5 against the surface it is on, and keeps its hue. A colour is never the only sign: a driver
always has a code, a tyre a letter, a flag a name.

## Type

Sofia Sans for text. Sofia Sans Extra Condensed at weight 900, in its true italic, for names and the
large numerals. Both are under the SIL Open Font License and are served by the app. Lap times and
columns use tabular figures.

| Role | Size | Style |
|---|---|---|
| Hero | 56 to 128 px, by width | Extra condensed, 900, italic |
| Page title | 44 to 88 px | Extra condensed, 900, italic |
| Section | 28 px | Extra condensed, 800, italic |
| Text | 15 px | Regular |
| Label | 13 px, sentence case | Regular, `mist` |

## Shape and space

- One angle: 12 degrees, the slope of the italic. Slabs, tabs, buttons and the kerb share it. Things
  that hold data (tables, charts, fields) stay square.
- The kerb, slanted red and white blocks, is the site's signature. It appears once per page, under the
  header, and nowhere near a chart.
- Spacing in steps of 4 px. Content is at most 1600 px wide, and heroes run to the edges.
- A team is a bar of colour at the left edge, as on a timing screen.

## Motion

Motion explains a change: a place gained, a stop made, a plan revised.

| Token | Time | For |
|---|---|---|
| `quick` | 120 ms | Answers to a pointer or key |
| `move` | 320 ms | A thing that goes from one place to another |
| `scene` | 900 ms | The one entrance of a page |

Things that arrive use `cubic-bezier(0.16, 1, 0.3, 1)`. Things that change places use
`cubic-bezier(0.65, 0, 0.35, 1)`. Text and controls are there and usable from the first frame: only
decoration waits. No scroll effects, no sound.

With reduced motion, changes are instant and every scene is a still, complete picture. The reader can
still turn a circuit by hand.

## 3D

See [ADR 0009](adr/0009-three-dimensions-from-measured-laps.md). A scene is always an addition: the
same information is there as SVG and text, drawn first, and it stays when WebGL is missing.

## Pictures

See [ADR 0008](adr/0008-photographs-from-wikimedia-commons.md). Without a picture, a driver is a card
with number, code and team colour, and a race is its circuit. That is a finished design and not a gap.

## The views

| View | Changes |
|---|---|
| Home | Hero with the latest circuit turning in 3D. Races as cards with their outline, a season switch and a search |
| Race header | Circuit in 3D, name, laps, length and climb, conditions, podium. Drivers in a strip of cards instead of a list |
| Strategy | A pit board with the driver in the team's colour. Bars draw in, rows glide when sorted |
| What if | The old answer stays as a ghost while the new one moves into place |
| Outcomes | Expected podium, marked as a forecast. Distributions grow in |
| Tyres | A 3D tyre that wears with the slider, beside the chart it follows |
| Undercut | Two cars through the stop and the out-lap, from the numbers returned |
| Replay | All cars on the 3D circuit, with a timing tower and the engine's call |
| Race facts | Classification with places gained, and the flags on a lap line |
| Method | Same look, no spectacle. Poor results stay as prominent as good ones |
| Waiting | Start lights: one light per fifth of real progress. No lights where nothing can be measured |

## Plan

All steps were done on 2026-12-24: theme, first page, header and circuits, then photographs, the replay
and the other views, then a review of every view at 1920, 1280 and 375 px with a real race, the demo
race, no pictures and reduced motion.
