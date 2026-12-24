# Sources

Everything here was checked on 2026-12-24 unless a row says otherwise. Coverage figures come
from `python3 scripts/probe_openf1.py .probe`, which anyone can rerun without an account.

## Data sources

### OpenF1 (default)

| Topic | Finding | Source |
|---|---|---|
| Access | Data from 2023 on is free without login. Real-time data is paid | [docs](https://openf1.org/docs/) |
| Live window | A session counts as live from 30 minutes before it starts to 30 minutes after it ends | [FAQ](https://openf1.org/#faq) |
| Rate limit | 3 requests per second and 30 per minute. We hit HTTP 429 during testing | [pricing](https://openf1.org/) |
| Batching | Repeating `session_key` returns several races in one request. Works, but we did not find it documented | our requests |
| Empty result | HTTP 404 with `{"detail":"No results found."}`, not an empty list | our requests |
| Terms | Educational, research and non-commercial fan use. The site footer and the repository licence are CC BY-NC-SA 4.0 | [home](https://openf1.org/), [LICENSE](https://github.com/br-g/openf1/blob/main/LICENSE) |
| Credit | Not required, appreciated | [FAQ](https://openf1.org/#faq) |
| Positions | `location` gives x, y and z about 3.7 times a second. The docs say the place across the track is missing, and do not name the unit | [docs](https://openf1.org/docs/) |
| Unit of positions | A tenth of a metre. One lap then measures 4.61, 6.94 and 3.25 km at Barcelona, Spa and Monaco, against official lengths of 4.657, 7.004 and 3.337 km ([1](https://en.wikipedia.org/wiki/Circuit_de_Barcelona-Catalunya), [2](https://en.wikipedia.org/wiki/Circuit_de_Spa-Francorchamps), [3](https://en.wikipedia.org/wiki/Circuit_de_Monaco)) | our requests, `pitwall media fetch` |
| Heights | Same unit. They repeat between seasons to within a metre: 102 m at Spa, 42 m at Monaco. **Not verified** against a survey | our requests |
| Races without a usable lap of positions | Monaco 2026 (none for its fastest laps) and Hungaroring 2026 (laps not fully covered). The other 91 have one | our requests |
| `headshot_url`, `circuit_image` | Both point to `media.formula1.com`. They are Formula 1's own files, and we found no permission to reuse them. **Not used** | our requests |

Not stated by OpenF1: explicit rules on redistributing the data. We treat it as
non-redistributable.

**Coverage, 93 completed races** (22, 24, 24 and 23 for 2023 to 2026):

| Check | Result | What we do |
|---|---|---|
| Lap completeness | Miami 2025 has 559 of 1002 laps (laps 2 to 24 missing). All other races have at least 98% | Fill from Jolpica or exclude |
| Pit rows | None for the first six races of 2023 | Fill from Jolpica |
| Stationary time | First appears at Austin 2024. 1540 stops: 5th percentile 2.2 s, median 2.8 s, 95th 12.8 s | Fit the stationary part from Austin 2024 on, the lane part from earlier |
| Pit rows that are not tyre stops | 79 of 3279, such as cars led through the pit lane | A stop requires a new stint as well as a pit row |
| Red-flag lane times | 181 of 3270 lane times exceed 600 s | Exclude from pit-loss fits |
| Broken stints | 43 end before they start, 3 have an unknown compound | Reject or repair, and report |
| Pit timestamps | They mark the pit exit: the median is 20 s after the next lap starts | A stop covers the lane time before its timestamp |
| Starting grid | Stored under the qualifying session, not the race. Includes grid penalties (checked on Spa 2024) | Adapter handles it |
| Red flags | Monaco 2026 has no red-flag entry, only "SESSION ABORTED" | A red flag runs from "SESSION ABORTED" or "RED FLAG" to the next "SESSION STARTED" |
| Stints one lap early | At Melbourne, Montreal and Monaco, every season, a new stint is recorded on the lap of the stop. Pit records and out-lap flags agree it starts one lap later. About 490 stints | Moved one lap later, judged stint by stint, and noted |
| Same tyres, new stint | A drive through the pit lane opens a new stint with the same compound and an age that simply continues, such as behind the Safety Car at the end of Montreal 2025. 267 cases | Joined to the stint before |
| Miami 2025 | Besides the missing laps, lap 1 is a copy of lap 25, and stints start up to 8 laps late | Rebuilt with Jolpica: 446 laps filled, 19 replaced, 15 stints moved |
| Pit rows on the wrong lap | Melbourne 2026: pit rows disagree with the stints, and Jolpica agrees with the stints | A stint moves only if Jolpica and a pit row both contradict it |
| Formation-lap tyres | Spa 2025 and Sepang 2026 list tyre changes on laps 1 and 2 with no pit record | Not repaired. Both races are graded degraded, and both are wet |
| Track status | No endpoint. Must be derived from race-control messages | Adapter parses messages |
| Message wording | 2026 uses "VSC DEPLOYED", earlier seasons "VIRTUAL SAFETY CAR DEPLOYED". "CHEQUERED FLAG" contains "RED FLAG" | Tested parser |

Safety Car deployments by season, 2023 to 2026: 16, 13, 17, 16. VSC: 10, 9, 13, 28. With
about 60 of each over four seasons, per-circuit rates must be shrunk heavily.

### Jolpica-F1 (gap filling, results, older seasons)

| Topic | Finding | Source |
|---|---|---|
| Rate limit | 4 requests per second, 500 per hour, "will decrease in the future" | [rate limits](https://github.com/jolpica/jolpica-f1/blob/main/docs/rate_limits.md) |
| Page size | Default 30, maximum 100. A request for 1000 was capped at 100. For laps, the limit counts driver-laps, so one race takes about 11 requests | [docs](https://github.com/jolpica/jolpica-f1/blob/main/docs/README.md), our requests |
| History | Laps from 1996, pit stops from 2011. No tyre compounds in the documented fields | [laps](https://github.com/jolpica/jolpica-f1/blob/main/docs/endpoints/laps.md), [pit stops](https://github.com/jolpica/jolpica-f1/blob/main/docs/endpoints/pitstops.md) |
| Client | A custom User-Agent is required. We send a generic project name and no personal details | [docs](https://github.com/jolpica/jolpica-f1/blob/main/docs/README.md) |
| Terms | Data is CC BY-NC-SA 4.0, non-commercial. Code is Apache-2.0 | [TERMS](https://github.com/jolpica/jolpica-f1/blob/main/TERMS.md) |

**Reachability:** early on 2026-12-24 the development machine could not open port 443 on the
API host, while the API answered from another network. It has come and gone several times
since, while other hosts stayed reachable. The cause is unknown. The app must therefore run without Jolpica, and report the gaps it could not fill.

**Throttling:** a burst of 3 requests per second drew HTTP 429 with a 36 s wait, below the
published limit. We send at most 2 per second and honour `Retry-After`.

### FastF1 (optional)

| Topic | Finding | Source |
|---|---|---|
| Version | 3.10.0, released 2026-11-28. Python 3.10 to 3.15, MIT | [PyPI](https://pypi.org/project/fastf1/) |
| Login | Needs an **active F1TV Access, Pro or Premium subscription** for most data. The docs do not say a free account is enough | [accounts](https://docs.fastf1.dev/api_reference/accounts_auth.html) |
| Credentials | `F1_USERNAME`, `F1_PASSWORD`, `FASTF1_AUTH_METHOD`. Tokens last about four days | same page |
| Errors | `fastf1.exceptions.F1AuthError` when sign-in fails | [exceptions](https://docs.fastf1.dev/api_reference/exceptions.html) |
| Types | Time columns are `[us]`. Requires numpy >= 2.0, supports pandas 3 | [changelog](https://docs.fastf1.dev/changelog/index.html) |

Not tested: we have no F1TV login, so the adapter will be built against hand-made responses
and labelled untested against the live service until someone with a subscription runs it.

### Wikimedia Commons (photographs)

| Topic | Finding | Source |
|---|---|---|
| Client | A User-Agent that names the program is required, and contact details are asked for. We name the project and give no personal details | [policy](https://foundation.wikimedia.org/wiki/Policy:Wikimedia_Foundation_User-Agent_Policy) |
| Pace | One request after the other. Robots stay below 10 at once and 20 per second | [etiquette](https://www.mediawiki.org/wiki/API:Etiquette), [robot policy](https://wikitech.wikimedia.org/wiki/Robot_policy) |
| Limit | 10 requests a minute without contact details in the User-Agent, 200 with them. We hit HTTP 429 during testing | [rate limits](https://www.mediawiki.org/wiki/Wikimedia_APIs/Rate_limits) |
| Pictures | 94 in `configs/media.yaml`: 31 of 31 drivers, 40 of 41 cars, 23 of 26 circuits | `configs/media.yaml` |
| Doubtful licences | Interlagos: published by the state government, but credited to a Formula 1 photographer. Jeddah: "taken from up above", without a source, and it looks like satellite imagery. **Not used** | their Commons pages |
| Sizes | Thumbnails only in standard widths: 20, 40, 60, 120, 250, 330, 500, 960, 1280, 1920 and 3840 px. Others are refused | [thumbnail sizes](https://www.mediawiki.org/wiki/Common_thumbnail_sizes) |

### Checks on the cleaned data

`uv run python scripts/check_races.py` compares stored races with official facts the pipeline
does not use. On 2026-12-24, over 93 races:

- the winner's official time matches the sum of their laps in all 92 races where it can be
  computed, to within 0.63 s;
- 77 finishers have an official gap that differs from the gap on track, and every difference is
  a multiple of 5 s, as time penalties are;
- 94.4% of green laps more than 12 s slower than the driver's median are pit laps. Many of the
  others are in races with a red flag, so the lap-time fit must still reject outliers.

Quality grades, with Jolpica reachable: 91 ok and 2 degraded (Spa 2025 and Sepang 2026, both
wet races with tyre changes before the start).

## Rules

Read from the FIA PDFs listed on the
[FIA regulations page](https://www.fia.com/regulation/category/110).

| Rule | Finding | Document |
|---|---|---|
| Two dry compounds | At least two dry specifications in the race, one of them mandatory, unless intermediates or wets were used. Penalty: disqualification, or 30 s if the race cannot restart | 2023 Issue 8, 2024 Issue 7, 2025 Issue 5 Art. 30.5m, 2026 Section B Issue 9 Art. B6.3.6 |
| Monaco three sets | **2025 only.** Absent from the 2023 and 2024 texts and from 2026 Issue 6, the issue in force on race day, 7 June 2026 | 2025 Issue 5 Art. 30.5m, 2026 Section B Issue 6 |
| Dry tyre sets | 13 per driver, 12 on sprint weekends, in all four seasons. Some tyre-test events differ and are not modelled | 2026 Section B Art. B6.3.4, Art. 30.2a in 2023 to 2025 |
| Pit stops under SC or VSC | Allowed only to change tyres | 2026 Section B Art. B5.12.3, B5.13.3 |
| Red flag | Wheels and tyres may be changed | 2026 Section B Art. B5.14.4, Art. 57.4 in 2023 to 2025 |
| 5 s and 10 s penalties | Served at the next stop, or added to race time if there is none | 2026 Section B Art. B1.9.5, B1.9.6 |
| Pit-lane limit | 80 km/h in general | 2026 Section B Art. B1.6.3, Art. 34.7 in 2023 to 2025 |
| Points | 25-18-15-12-10-8-6-4-2-1, with reduced tables for shortened races | 2026 Section A Issue 3 |
| Fastest-lap point | 2023 and 2024 only | 2023 Issue 8, 2024 Issue 7. Not found in 2025 or 2026 |

**Tyre-life limits** are set per event and are not in the regulations we read:

| Event | Limit | Evidence |
|---|---|---|
| Qatar 2023 | 18 laps per set, Safety Car laps not counted | [Wikipedia](https://en.wikipedia.org/wiki/2023_Qatar_Grand_Prix). Longest tyre age in OpenF1 is 20 |
| Qatar 2025 | 25 laps per set | [Wikipedia](https://en.wikipedia.org/wiki/2025_Qatar_Grand_Prix). Longest tyre age in OpenF1 is 25 |
| Qatar 2026 | 27 laps per set | [Wikipedia](https://en.wikipedia.org/wiki/2026_Qatar_Grand_Prix). Longest tyre age in OpenF1 is 27 |

## 2026 season

- 11 teams and 22 cars, counted in OpenF1's Abu Dhabi entry list.
- 23 races. The Saudi Arabian race was cancelled. The Bahrain Grand Prix moved to Sepang on
  4 October ([Wikipedia](https://en.wikipedia.org/wiki/2026_Bahrain_Grand_Prix_in_Malaysia)).
  OpenF1 calls the circuit "Kuala Lumpur" with country "Bahrain", so circuits must be keyed
  by circuit and never by country.
- Madrid and Sepang have no earlier races in our data.

## Still open

| Item | Status |
|---|---|
| Compound nominations (C1 to C6 per event) | 48 of 93 events have a source, listed in `configs/nominations.yaml`. The others keep SOFT, MEDIUM and HARD as unmapped labels |
| Fuel effect per lap | No citable per-lap value found. The common "0.03 s per kg" traces to a forum post, and [Michelin](https://simulation.michelin.com/canopy/technical-articles/fuel-saving-secrets-why-f1-cars-conserve-fuel-while-f2-cars-go-all-out) gives race-level figures. [Heilmeier et al.](https://www.mdpi.com/2076-3417/10/21/7805) model the term without publishing a coefficient. Phase 2 uses a weak prior and says so |
| Qatar limits | No FIA or Pirelli primary text read |
| Jolpica ids for Sakhir, Jeddah and Imola | Not in the 2026 calendar, so unconfirmed until the API is reachable |
