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
- Roads: OpenStreetMap road network of Greece, © OpenStreetMap contributors, ODbL 1.0 (Geofabrik extract), routed by car with OSRM, file greece-261204.osm.pbf, downloaded 2026-12-05T14:20:54+00:00. Cells routed: 31,049; cells with no road route to any hospital: 0.
- Wildfires: burnt share of each regional unit, 2016 to 2026, from [THRIVE Phase 3](https://github.com/uomoathens/thrive/tree/main/results/phase-c).
- Floods: share of each cell under water in Storm Daniel, from [THRIVE Phase 1](https://github.com/uomoathens/thrive/tree/main/results/phase-b), for 2,530 cells in Thessaly.
- Schools: the file lists 17,361 schools, of which 5,182 have no coordinates and 29 % of the rest share their point with another school. Schools are therefore not used in any ranking until a more complete official source is found.

## Older people and children beyond reach of a public general hospital

By road, time is the fastest car route on the OpenStreetMap network, ferries included where the map gives their duration. In a straight line, distance runs from the centre of each 1 km cell to the nearest hospital on the same piece of land, so an island without a hospital counts as having none. Pieces of land less than 250 m apart, such as Kassandra across the Potidea canal or Lefkada across its channel, count as one piece, since bridges join them.

| Measure | Residents aged 65+ or under 15 beyond it | Share of all aged 65+ or under 15 |
| --- | --- | --- |
| beyond 30 minutes | 651,168 | 17.2 % |
| beyond 45 minutes | 304,745 | 8.0 % |
| beyond 60 minutes | 148,480 | 3.9 % |
| beyond 20 km | 572,632 | 15.1 % |
| beyond 30 km | 254,640 | 6.7 % |
| beyond 45 km | 92,662 | 2.4 % |

Residents with no public general hospital on their own piece of land: 197,037.

## Municipalities in the top 10 % under every travel time

A municipality is kept here only if its share of older people and children beyond reach is in the top group under each threshold. One that enters under a single threshold is not kept.

| Municipality code | Largest community | Regional unit | Residents (grid) | Aged 65+ or under 15 | Share beyond 45 minutes | No hospital on its land | Burnt share |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0304 | Ψευδοκοινοτητα Σαμοθρακης | Evros | 2,566 | 990 | 100 % | 2,566 | 24.2 % |
| 0401 | Κοινότητα Θάσου | Thasos, Kavala | 13,043 | 5,124 | 100 % | 13,043 | 6.1 % |
| 2501 | Ψευδοκοινοτητα Σκιαθου | Magnisia, Sporades | 5,795 | 1,944 | 100 % | 5,795 | 3.4 % |
| 2502 | Ψευδοκοινοτητα Αλοννησου | Magnisia, Sporades | 3,161 | 1,208 | 100 % | 3,161 | 3.4 % |
| 2503 | Κοινότητα Σκοπέλου | Magnisia, Sporades | 4,531 | 1,779 | 100 % | 4,531 | 3.4 % |
| 2904 | Κοινότητα Ιστιαίας | Evvoia | 19,165 | 8,019 | 100 % | 0 | 17.0 % |
| 2907 | Κοινότητα Μαντουδίου | Evvoia | 12,168 | 5,210 | 100 % | 0 | 17.0 % |
| 2908 | Ψευδοκοινοτητα Σκυρου | Evvoia | 2,942 | 1,139 | 100 % | 2,942 | 17.0 % |
| 3202 | Κοινότητα Γαΐου | Kerkyra | 2,454 | 980 | 100 % | 2,454 | 3.8 % |
| 4104 | Κοινότητα Κρανιδίου | Argolida, Arkadia | 13,519 | 5,325 | 100 % | 0 | 1.8 % |

The same test on the 6,137 local communities keeps 66 of them; they are listed in the sheet Communities of the workbook.

## Limits

Road times assume a car, free-flowing traffic and the road map as mapped in OpenStreetMap; they leave out waiting for a ferry, and a cell whose centre is far from any road is placed on the nearest road. Where there is no hospital on the island or peninsula, the route needs a ferry whose duration the map often does not hold, so those cells count as beyond every threshold and are left out of the mean travel times. Straight-line distances understate the road, above all in the mountains. The hospital file lists hospitals only, not health centres, so it says nothing about primary care. Municipality codes are the first four digits of the ELSTAT code of each local community; the workbook names each municipality by its largest community, not by its official name. Statistical offices may adjust small counts on the grid to protect confidentiality, so single cells are approximate even where the totals match the census. The ranking says where the gap is largest; it does not say what to build. That is the next step, where the network of the book learns the need and explains every recommendation.

## Sources

- Eurostat GISCO Local Administrative Units 2021 (Kallikratis and Kleisthenis municipalities): https://gisco-services.ec.europa.eu/distribution/v2/lau/gpkg/LAU_RG_01M_2021_3035.gpkg (retrieved 2026-12-05T14:24:23+00:00, SHA-256 3d7199c0b8804078...)
- Eurostat GISCO NUTS 2021, level 3 (Greek regional units): https://gisco-services.ec.europa.eu/distribution/v2/nuts/geojson/NUTS_RG_01M_2021_4326_LEVL_3.geojson (retrieved 2026-12-05T14:24:25+00:00, SHA-256 554336d416056abc...)
- Eurostat census grid 2021 (1 km), based on the 2021 census of ELSTAT, version 3 (30 May 2026): https://gisco-services.ec.europa.eu/census/2021/Eurostat_Census-GRID_2021_V3.zip (retrieved 2026-12-05T14:24:55+00:00, SHA-256 18a467e3d96b71dd...)
- Eurostat GISCO healthcare services, 2023 edition (hospitals reported by Greece; the reference date is read from the file): https://gisco-services.ec.europa.eu/pub/healthcare/2023/csv/EL.csv (retrieved 2026-12-05T14:25:00+00:00, SHA-256 37edfccff7f15a64...)
- Eurostat GISCO education services 2023 (schools reported by the Greek Ministry of Education): https://gisco-services.ec.europa.eu/pub/education/2023/csv/EL.csv (retrieved 2026-12-05T14:25:01+00:00, SHA-256 48659dd445375248...)
- OpenStreetMap road network of Greece, © OpenStreetMap contributors, ODbL 1.0 (Geofabrik extract), routed by car with OSRM: https://download.geofabrik.de/europe/greece-latest.osm.pbf (retrieved 2026-12-05T14:20:54+00:00, SHA-256 52d3885a867c21e7...)
- THRIVE results (uomoathens/thrive), Phase 3 wildfires: https://raw.githubusercontent.com/uomoathens/thrive/main/results/phase-c/phase-c.xlsx (retrieved 2026-12-05T14:26:13+00:00, SHA-256 62c1eb74e53a10e0...)
- THRIVE results (uomoathens/thrive), Phase 1 Storm Daniel cells: https://raw.githubusercontent.com/uomoathens/thrive/main/results/phase-b/cells.gpkg (retrieved 2026-12-05T14:26:13+00:00, SHA-256 344b7719c8e7e139...)
