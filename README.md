# EGSUPF

**Equity-Aware Graph Spatio-Demographic Urban Planning Framework**

**Dimitrios Sargiotis** · National Technical University of Athens · [users.ntua.gr/dims](https://users.ntua.gr/dims/)

**[See the interactive results →](https://uomoathens.github.io/egsupf/)**

EGSUPF is the companion software to the framework of the same name in the book *City of the Future: Data-Driven Urban Design and AI Innovation* (Springer, forthcoming). It is also a companion of [THRIVE](https://github.com/uomoathens/thrive), the software of the book *AI for Resilient Cities*, and reads THRIVE's published results on floods and wildfires.

The book asks a plain question: when a country decides where to build the next hospital, school or service, does the money go where people need it most? EGSUPF answers it for the whole of Greece, one square kilometre at a time, with official data only.

## What this release does

Version 0.2.0 is the data step. It builds one table of every inhabited square kilometre of Greece and checks it against the census before anything else is built on it.

For each 1 km cell it records:

- how many people live there, how many are aged 65 or over and how many are under 15, from the 2021 census;
- how many minutes it takes by car to reach the nearest public general hospital, over the road network of Greece, ferries included where the map gives their duration;
- how far that hospital is in a straight line on the same piece of land, so that an island without a hospital counts as having none, whatever the distance across the sea;
- how much of its regional unit has burnt since 2016, from THRIVE Phase 3;
- how much of it was under water in Storm Daniel, from THRIVE Phase 1, for the cells of Thessaly.

It then counts the older people and children who live beyond 30, 45 and 60 minutes of a hospital, and beyond 20, 30 and 45 km, and adds them up for each municipality (333 codes in the 2021 file) and each of the 6,137 local communities. A municipality is listed as a priority only if it ranks in the top tenth under every one of the three travel times, so the list does not depend on a single choice of threshold.

## Where the data come from

Every source is official, except the road map, which comes from OpenStreetMap, the open map of the world. Every file is recorded with the date it was downloaded and its SHA-256 fingerprint in `results/data/sources.json`.

| What | Source |
| --- | --- |
| Population by age, 1 km grid | Eurostat census grid 2021, built from the 2021 census of ELSTAT under Regulation (EU) 2018/1799 |
| Local communities | Eurostat GISCO, Local Administrative Units 2021; municipalities are formed from the first four digits of their ELSTAT code |
| Regional units | Eurostat GISCO, NUTS 2021 level 3 |
| Hospitals | Eurostat GISCO, healthcare services, as reported by Greece; the reference date is read from the file |
| Roads | OpenStreetMap, © OpenStreetMap contributors, Open Database License 1.0, Geofabrik extract for Greece, routed with OSRM inside the workflow |
| Wildfires | THRIVE Phase 3, burnt area by regional unit from EFFIS, checked against the Hellenic Parliamentary Budget Office |
| Floods | THRIVE Phase 1, Copernicus Emergency Management Service, activation EMSR692 |

Schools are downloaded too, from Eurostat GISCO education services, but about three in ten records of the Greek file carry no coordinates, so schools are reported and not ranked until a more complete official source is found.

## The check before anything else

The grid is summed over Greece and compared with the official census totals of ELSTAT: 10,482,487 residents and 2,388,507 residents aged 65 or over. If the difference is larger than the tolerance set in `config/greece.toml`, the run says so at the top of `results/data/report.md` and nothing is built on it.

## How it runs

The data step runs on GitHub. The workflow `data` downloads the sources, builds the road network of Greece, builds the table and commits the results to `results/data`, where anyone can read them. For the author, the same step runs by hand with:

```
pip install -e ".[dev]"
pytest
egsupf data
```

After every run of the data step, the workflow `site` rebuilds the interactive page `docs/index.html` from the results, in English and Greek, and GitHub Pages publishes it.

`egsupf info` lists the seven layers of the framework and which of them this release covers, and `egsupf cite` prints the citation of the book.

## What comes next

The next release adds the network of the book. It reads the cells as a graph, learns where the need for each service is greatest with a loss that gives more weight to the most vulnerable, ranks the places where an intervention would help most, and explains every recommendation feature by feature with Shapley values. Its results will appear on the interactive page next to THRIVE.

## Limits

Road times assume a car and free-flowing traffic, follow the roads as mapped in OpenStreetMap, and leave out the wait for a ferry. Straight-line distances understate the road, above all in the mountains. The hospital file lists hospitals only, not health centres. Municipalities are named in the workbook by their largest community, not by their official name. Small counts on the grid may be adjusted by the statistical office to protect confidentiality, so single cells are approximate even where the totals match.

## Licence

Copyright (c) 2026 Dimitrios Sargiotis. All rights reserved. The code is public so that it can be read and checked, not used. No part of it may be used, run, copied, modified or redistributed, for any purpose, without the written permission of Dimitrios Sargiotis. See `LICENSE`.
