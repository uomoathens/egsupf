# EGSUPF

**Equity-Aware Graph Spatio-Demographic Urban Planning Framework**

**Dimitrios Sargiotis** · National Technical University of Athens · [users.ntua.gr/dims](https://users.ntua.gr/dims/)

EGSUPF is the companion software to the framework of the same name in the book *City of the Future: Data-Driven Urban Design and AI Innovation* (Springer, forthcoming). It is also a companion of [THRIVE](https://github.com/uomoathens/thrive), the software of the book *AI for Resilient Cities*, and reads THRIVE's published results on floods and wildfires.

The book asks a plain question: when a country decides where to build the next hospital, school or service, does the money go where people need it most? EGSUPF answers it for the whole of Greece, one square kilometre at a time, with official data only.

## What this release does

Version 0.1.0 is the data step. It builds one table of every inhabited square kilometre of Greece and checks it against the census before anything else is built on it.

For each 1 km cell it records:

- how many people live there, how many are aged 65 or over and how many are under 15, from the 2021 census;
- how far it is to the nearest public general hospital and to the nearest primary school on the same piece of land, so that an island without a hospital counts as having none, whatever the distance across the sea;
- how much of its regional unit has burnt since 2016, from THRIVE Phase 3;
- how much of it was under water in Storm Daniel, from THRIVE Phase 1, for the cells of Thessaly.

It then counts the older people and children who live beyond 20, 30 and 45 km of a hospital, and lists the local units that rank in the top tenth under every one of those distances. A unit that enters the list only under one distance is left out, so the list does not depend on a single choice of threshold.

## Where the data come from

Every source is official, and every file is recorded with the date it was downloaded and its SHA-256 fingerprint in `results/data/sources.json`.

| What | Source |
| --- | --- |
| Population by age, 1 km grid | Eurostat census grid 2021, built from the 2021 census of ELSTAT under Regulation (EU) 2018/1799 |
| Local administrative units | Eurostat GISCO, Local Administrative Units 2021 |
| Regional units | Eurostat GISCO, NUTS 2021 level 3 |
| Hospitals | Eurostat GISCO, healthcare services 2023, as reported by Greece |
| Schools | Eurostat GISCO, education services 2023, as reported by the Greek Ministry of Education |
| Wildfires | THRIVE Phase 3, burnt area by regional unit from EFFIS, checked against the Hellenic Parliamentary Budget Office |
| Floods | THRIVE Phase 1, Copernicus Emergency Management Service, activation EMSR692 |

## The check before anything else

The grid is summed over Greece and compared with the official census totals of ELSTAT: 10,482,487 residents and 2,388,507 residents aged 65 or over. If the difference is larger than the tolerance set in `config/greece.toml`, the run says so at the top of `results/data/report.md` and nothing is built on it.

## How it runs

The data step runs on GitHub. The workflow `data` downloads the sources, builds the table and commits the results to `results/data`, where anyone can read them. For the author, the same step runs by hand with:

```
pip install -e ".[dev]"
pytest
egsupf data
```

`egsupf info` lists the seven layers of the framework and which of them this release covers, and `egsupf cite` prints the citation of the book.

## What comes next

The next release adds the network of the book. It reads the cells as a graph, learns where the need for each service is greatest with a loss that gives more weight to the most vulnerable, ranks the places where an intervention would help most, and explains every recommendation feature by feature with Shapley values. Its results will appear on the interactive page next to THRIVE.

## Limits

Distances are straight lines, so they understate the road, above all in the mountains. The hospital file lists hospitals only, not health centres. Some schools are placed on the centre of their village rather than on the building. Small counts on the grid may be adjusted by the statistical office to protect confidentiality, so single cells are approximate even where the totals match.

## Licence

Copyright (c) 2026 Dimitrios Sargiotis. All rights reserved. The code is public so that it can be read and checked, not used. No part of it may be used, run, copied, modified or redistributed, for any purpose, without the written permission of Dimitrios Sargiotis. See `LICENSE`.
