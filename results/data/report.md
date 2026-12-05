# EGSUPF data step: who lives far from a hospital, across all of Greece

Generated automatically by `egsupf data`. `sources.json` records every file that was downloaded, when, and its SHA-256 fingerprint.

## Verdict on the data

The grid matches the official census totals within tolerance, so the tables below can be used.

| Check | EGSUPF | Official | Difference | Within tolerance | Source |
| --- | --- | --- | --- | --- | --- |
| Resident population, 2021 census | 10,442,173 | 10,482,487 | -0.38 % | yes | ELSTAT, Results of the 2021 Population and Housing Census, 17 March 2023 (resident population) |
| Residents aged 65 and over, 2021 census | 2,381,257 | 2,388,507 | -0.30 % | yes | ELSTAT, Results of the 2021 Population and Housing Census (persons aged 65 and over) |

## What was used

- Census grid: version 3 (30 May 2026), 31,049 populated cells of 1 km in Greece.
- Municipalities: 333 (by the first four digits of the ELSTAT code), made of 6,137 local communities, on 506 separate pieces of land.
- Hospitals: 117 of 272 in the file (filter: public_private in ['PUBLIC'], facility_type in ['ΓΕΝΙΚΑ ΝΟΣΟΚΟΜΕΙΑ']); reference date in the file: 23/05/2025.
- Roads: not available in this run (no routing service in this run), so only straight-line distances are reported.
- Wildfires: burnt share of each regional unit, 2016 to 2026, from [THRIVE Phase 3](https://github.com/uomoathens/thrive/tree/main/results/phase-c).
- Floods: share of each cell under water in Storm Daniel, from [THRIVE Phase 1](https://github.com/uomoathens/thrive/tree/main/results/phase-b), for 2,530 cells in Thessaly.
- Schools: the file lists 17,361 schools, of which 5,182 have no coordinates and 29 % of the rest share their point with another school. Schools are therefore not used in any ranking until a more complete official source is found.

## Older people and children beyond reach of a public general hospital

By road, time is the fastest car route on the OpenStreetMap network, ferries included where the map gives their duration. In a straight line, distance runs from the centre of each 1 km cell to the nearest hospital on the same piece of land, so an island without a hospital counts as having none. Pieces of land less than 250 m apart, such as Kassandra across the Potidea canal or Lefkada across its channel, count as one piece, since bridges join them.

| Measure | Residents aged 65+ or under 15 beyond it | Share of all aged 65+ or under 15 |
| --- | --- | --- |
| beyond 20 km | 572,632 | 15.1 % |
| beyond 30 km | 254,640 | 6.7 % |
| beyond 45 km | 92,662 | 2.4 % |

Residents with no public general hospital on their own piece of land: 197,037.

## By region

| Region | Municipalities | Residents (grid) | Residents (ELSTAT) | Aged 65+ or under 15 | Share beyond 30 km | Priority municipalities |
| --- | --- | --- | --- | --- | --- | --- |
| EL42 | 34 | 318,072 | 0 | 112,271 | 28.9 % | 0 |
| EL41 | 11 | 192,556 | 0 | 73,843 | 14.3 % | 0 |
| EL65 | 26 | 536,772 | 0 | 208,781 | 13.5 % | 0 |
| EL64 | 25 | 506,243 | 0 | 196,032 | 13.0 % | 1 |
| EL61 | 25 | 687,393 | 0 | 265,994 | 11.9 % | 3 |
| EL54 | 18 | 318,645 | 0 | 128,331 | 10.9 % | 0 |
| EL51 | 22 | 559,066 | 0 | 210,455 | 8.9 % | 2 |
| EL43 | 24 | 619,580 | 0 | 223,426 | 8.3 % | 0 |
| EL62 | 11 | 203,000 | 0 | 75,716 | 6.9 % | 3 |
| EL52 | 39 | 1,790,149 | 0 | 649,325 | 4.7 % | 1 |
| EL63 | 19 | 645,387 | 0 | 238,597 | 4.1 % | 0 |
| EL53 | 13 | 252,938 | 0 | 95,854 | 2.7 % | 0 |
| EL30 | 66 | 3,812,372 | 0 | 1,313,149 | 2.1 % | 6 |

## Municipalities in the top 10 % under every distance

A municipality is kept here only if its share of older people and children beyond reach is in the top group under each threshold. One that enters under a single threshold is not kept.

| Municipality | Region | Residents (grid) | Aged 65+ or under 15 | Share beyond 30 km | No hospital on its land | Burnt share |
| --- | --- | --- | --- | --- | --- | --- |
| Ψευδοκοινοτητα Σαμοθρακης (0304) | EL51 | 2,566 | 990 | 100 % | 2,566 | 24.2 % |
| Κοινότητα Θάσου (0401) | EL51 | 13,043 | 5,124 | 100 % | 13,043 | 6.1 % |
| Κοινότητα Κασσανδρείας (1303) | EL52 | 16,593 | 5,570 | 100 % | 16,593 | 0.5 % |
| Ψευδοκοινοτητα Σκιαθου (2501) | EL61 | 5,795 | 1,944 | 100 % | 5,795 | 3.4 % |
| Ψευδοκοινοτητα Αλοννησου (2502) | EL61 | 3,161 | 1,208 | 100 % | 3,161 | 3.4 % |
| Κοινότητα Σκοπέλου (2503) | EL61 | 4,531 | 1,779 | 100 % | 4,531 | 3.4 % |
| Ψευδοκοινοτητα Σκυρου (2908) | EL64 | 2,942 | 1,139 | 100 % | 2,942 | 17.0 % |
| Κοινότητα Γαΐου (3202) | EL62 | 2,454 | 980 | 100 % | 2,454 | 3.8 % |
| Κοινότητα Ιθάκης (3401) | EL62 | 2,858 | 1,177 | 100 % | 2,858 | 3.0 % |
| Κοινότητα Κατωμερίου (3602) | EL62 | 925 | 420 | 100 % | 925 | 0.0 % |
| Κοινότητα Σαλαμίνος (5201) | EL30 | 37,209 | 14,356 | 100 % | 37,209 | 7.3 % |
| Ψευδοκοινοτητα Υδρας (5202) | EL30 | 2,074 | 754 | 100 % | 2,074 | 7.3 % |
| Ψευδοκοινοτητα Αγκιστριου (5203) | EL30 | 1,139 | 458 | 100 % | 1,139 | 7.3 % |
| Κοινότητα Αίγινας (5204) | EL30 | 12,918 | 5,126 | 100 % | 12,918 | 7.3 % |
| Ψευδοκοινοτητα Πορου (5206) | EL30 | 3,319 | 1,323 | 100 % | 3,083 | 7.3 % |
| Ψευδοκοινοτητα Σπετσων (5207) | EL30 | 3,737 | 1,418 | 100 % | 3,737 | 7.3 % |

The same test on the 6,137 local communities keeps 57 of them; they are listed in the sheet Communities of the workbook.

## Limits

Road times assume a car, free-flowing traffic and the road map as mapped in OpenStreetMap; they leave out waiting for a ferry, and a cell whose centre is far from any road is placed on the nearest road. Where there is no hospital on the island or peninsula, the route needs a ferry whose duration the map often does not hold, so those cells count as beyond every threshold and are left out of the mean travel times. Straight-line distances understate the road, above all in the mountains. The hospital file lists hospitals only, not health centres, so it says nothing about primary care. Municipalities and regions carry their official names and codes from the ELSTAT table of the 2021 census by settlement; the grid sums for a municipality can differ from the ELSTAT count where a 1 km square straddles a boundary, above all in dense cities. Statistical offices may adjust small counts on the grid to protect confidentiality, so single cells are approximate even where the totals match the census. The ranking says where the gap is largest; it does not say what to build. That is the next step, where the network of the book learns the need and explains every recommendation.

## Sources

- Eurostat GISCO Local Administrative Units 2021 (Kallikratis and Kleisthenis municipalities): https://gisco-services.ec.europa.eu/distribution/v2/lau/gpkg/LAU_RG_01M_2021_3035.gpkg (retrieved 2026-12-05T14:42:39+00:00, SHA-256 3d7199c0b8804078...)
- Eurostat GISCO NUTS 2021, level 3 (Greek regional units): https://gisco-services.ec.europa.eu/distribution/v2/nuts/geojson/NUTS_RG_01M_2021_4326_LEVL_3.geojson (retrieved 2026-12-05T14:42:42+00:00, SHA-256 554336d416056abc...)
- Eurostat census grid 2021 (1 km), based on the 2021 census of ELSTAT, version 3 (30 May 2026): https://gisco-services.ec.europa.eu/census/2021/Eurostat_Census-GRID_2021_V3.zip (retrieved 2026-12-05T14:43:14+00:00, SHA-256 18a467e3d96b71dd...)
- Eurostat GISCO healthcare services, 2023 edition (hospitals reported by Greece; the reference date is read from the file): https://gisco-services.ec.europa.eu/pub/healthcare/2023/csv/EL.csv (retrieved 2026-12-05T14:43:19+00:00, SHA-256 37edfccff7f15a64...)
- Eurostat GISCO education services 2023 (schools reported by the Greek Ministry of Education): https://gisco-services.ec.europa.eu/pub/education/2023/csv/EL.csv (retrieved 2026-12-05T14:43:20+00:00, SHA-256 48659dd445375248...)
- THRIVE results (uomoathens/thrive), Phase 3 wildfires: https://raw.githubusercontent.com/uomoathens/thrive/main/results/phase-c/phase-c.xlsx (retrieved 2026-12-05T14:43:20+00:00, SHA-256 62c1eb74e53a10e0...)
- THRIVE results (uomoathens/thrive), Phase 1 Storm Daniel cells: https://raw.githubusercontent.com/uomoathens/thrive/main/results/phase-b/cells.gpkg (retrieved 2026-12-05T14:43:21+00:00, SHA-256 344b7719c8e7e139...)
