# 0009: Circuits in 3D from one measured lap

Status: accepted, 2026-12-24

## Context

OpenF1's `location` endpoint gives x, y and z for each car about 3.7 times a second. Its documentation
does not name the unit, and says the place across the track is missing.

The unit is a tenth of a metre. Read that way, one lap measures 4.61 km at Barcelona, 6.94 km at Spa and
3.25 km at Monaco, against official lengths of 4.657, 7.004 and 3.337 km. Heights use the same unit:
they repeat from season to season to within a metre, with 102 m at Spa and 42 m at Monaco. We found no
survey to check the heights against.

## Decision

- For each race, take the fastest green lap away from the pits, and ask only for that car during those
  seconds. Close the loop, smooth it, and keep 400 stations at equal distances, with the share of the
  lap time gone at each. A car drawn with it brakes where the real one did.
- Keep the result in `data/tracks/`, outside the race tables. `SCHEMA_VERSION` does not change.
- Draw it with Three.js through React Three Fiber, loaded only where a scene is shown.
- Say on screen what is not measured: the width, and the height drawn three times too tall.
- Two races of 2026, Monaco and the Hungaroring, have no usable lap. They show the nearest season at the
  same circuit, and the caption names that season.
- The replay places a car from the measured times at which it crossed the line. Between two crossings it
  follows the speeds of the measured lap, stretched to its own lap time. The page says so.
- There is no detailed 3D car. A model that looks right needs an artist, so the driver's real car is
  shown in a photograph, and the replay uses small, plainly symbolic cars.
- The demo race has an invented circuit, and says so.

## Consequences

- The line is the one a car drove. It cuts corners, so it is 1 to 3% shorter than the official length.
- Every scene has an SVG drawing of the same shape from the same angle. It is there before the 3D
  code arrives and stays when WebGL is missing.
- Measured on the reference machine (Ryzen 5 5625U, integrated graphics) at 1920 by 1080: 60 frames a
  second on the first page, in the replay at 60 times speed and in the tyre view.
- Three.js adds about a quarter of a megabyte, compressed, to the pages that use it. It arrives after
  the text is readable. The server compresses what it sends since this change.
- Fetching all shapes takes one request per race, about four minutes for four seasons.
