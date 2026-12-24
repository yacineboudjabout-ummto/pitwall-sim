# Changelog

Versions follow [Semantic Versioning](https://semver.org).

## Unreleased

The dashboard was redesigned. The engine and every number it gives are unchanged.

- Circuits in 3D for 91 of 93 races, each measured from one real lap. The other two show the nearest
  season at the same circuit.
- A replay of the whole race in 3D, from measured lap times, with a timing tower, three cameras, four
  speeds and the engine's call beside it.
- 94 photographs of drivers, cars and circuits from Wikimedia Commons, downloaded on request and
  credited one by one.
- Tyres in 3D that wear as the fitted curve says, an animated undercut, an expected podium, and a
  pit board for the advice. Changes in "What if" are drawn against the earlier answer.
- First page with cards, seasons and a search. Drivers are picked from a strip of cards.
- One shared theme for page, charts and scenes. Everything has a still form for reduced motion and a
  drawing for browsers without WebGL.
- API: `/races/{id}/track`, `/races/{id}/timing`, `/outlines`, `/media`, team colours, and compressed
  answers. Command: `pitwall media fetch`.

## 1.0.0, 2026-12-24

First release.

- Race data for 2023 to 2026 from OpenF1, with gaps filled from Jolpica-F1 and a quality grade per race.
- Models of tyre wear, pace, pit stops, Safety Cars and overtaking, fitted on earlier races only.
- A compiled race simulator, and an optimizer that says when plans are too close to call.
- A backtest on 60 real races, published with its failures.
- An API, a dashboard with seven views of a race, and a command line.
- A synthetic demo race that needs no download.

Known gaps: rain is not simulated, and lapped cars are not modelled.
