# 0008: Photographs from Wikimedia Commons, downloaded by each user

Status: accepted, 2026-12-24

## Context

The dashboard should show the people, cars and places it talks about. OpenF1 gives a `headshot_url` and
a `circuit_image` for this. Both point to `media.formula1.com`: they are Formula 1's own pictures, and
nothing we found allows their reuse.

## Decision

- Pictures come only from Wikimedia Commons, under a public-domain, CC0, CC BY or CC BY-SA licence.
- `configs/media.yaml` lists each one by hand: what it shows, the file, author, licence and source
  page. A picture goes in only after somebody has opened it and read its page. A driver
  is confirmed by the name in the file's description, its use in that driver's Wikipedia article and the
  team clothing, never by the face alone. A doubtful licence keeps a picture out.
- The list holds the SHA-1 of the file that was seen. If somebody replaces it on Commons, it is not used.
- `pitwall media fetch` downloads them one after the other in a standard thumbnail size, as Wikimedia
  asks, and keeps smaller WebP copies in the data folder. The repository holds the list and no picture.
- The API serves the files. A credits page names author and licence for all of them, and a large
  picture carries its own credit.
- Synthetic races never show a real person, team or place.

## Consequences

- Missing on 2026-12-24: the Alfa Romeo of 2023, and the circuits of Madrid, Jeddah and Interlagos. For
  the last two there were candidates whose licence looked doubtful.
- Some portraits are older than the season they stand for, such as Fernando Alonso (2017), Pierre Gasly
  (2017) and Sergio Perez (2019). They may show another team's clothing.
- The app has to look finished without any picture, because that is how it starts.
- Free pictures are missing for some drivers and cars. The gaps are listed, and not filled with a
  picture of something similar.
- Resized copies of CC BY-SA pictures stay under that licence. It does not extend to the code.
