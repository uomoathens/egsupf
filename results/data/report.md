# EGSUPF data step: who lives far from a hospital, across all of Greece

Generated automatically by `egsupf data`. `sources.json` records every file that was downloaded, when, and its SHA-256 fingerprint.

## Verdict on the data

The grid matches the official census totals within tolerance, so the tables below can be used.

| Check | EGSUPF | Official | Difference | Within tolerance | Source |
| --- | --- | --- | --- | --- | --- |
| Resident population, 2021 census | 10,442,173 | 10,482,487 | -0.38 % | yes | ELSTAT, Results of the 2021 Population and Housing Census, 17 March 2023 (resident population) |
| Residents aged 65 and over, 2021 census | 2,381,257 | 2,388,507 | -0.30 % | yes | ELSTAT, Results of the 2021 Population and Housing Census (persons aged 65 and over) |
| Municipalities whose population on the 1 km grid is within 25 % of the 2021 census | 321 | 333 | -3.60 % | yes | ELSTAT, 2021 Population and Housing Census, resident population by municipality |

## What was used

- Census grid: version 3 (30 May 2026), 31,049 populated cells of 1 km in Greece.
- Municipalities: 333 (by the first four digits of the ELSTAT code), made of 6,137 local communities, on 506 separate pieces of land.
- Hospitals: 117 of 272 in the file (filter: public_private in ['PUBLIC'], facility_type in ['ΓΕΝΙΚΑ ΝΟΣΟΚΟΜΕΙΑ']); reference date in the file: 23/05/2025.
- Roads: OpenStreetMap road network of Greece, © OpenStreetMap contributors, ODbL 1.0 (Geofabrik extract), routed by car with OSRM, file greece-261206.osm.pbf, downloaded 2026-12-07T17:26:03+00:00. Cells routed: 29,539; cells with no road route to any hospital: 1,510.
- Wildfires: burnt share of each regional unit, 2016 to 2026, from [THRIVE Phase 3](https://github.com/uomoathens/thrive/tree/main/results/phase-c).
- Floods: share of each cell under water in Storm Daniel, from [THRIVE Phase 1](https://github.com/uomoathens/thrive/tree/main/results/phase-b), for 2,530 cells in Thessaly.
- Schools: the file lists 17,361 schools, of which 5,182 have no coordinates and 29 % of the rest share their point with another school. Schools are therefore not used in any ranking until a more complete official source is found.

## Older people and children beyond reach of a public general hospital

By road, time is the fastest car route on the OpenStreetMap network, over roads and bridges but never by ferry. In a straight line, distance runs from the centre of each 1 km cell to the nearest hospital on the same piece of land, so an island without a hospital counts as having none. Pieces of land less than 250 m apart, such as Kassandra across the Potidea canal or Lefkada across its channel, count as one piece, since bridges join them.

| Measure | Residents aged 65+ or under 15 beyond it | Share of all aged 65+ or under 15 |
| --- | --- | --- |
| beyond 30 minutes | 651,537 | 17.2 % |
| beyond 45 minutes | 318,782 | 8.4 % |
| beyond 60 minutes | 163,011 | 4.3 % |
| beyond 20 km | 572,632 | 15.1 % |
| beyond 30 km | 254,640 | 6.7 % |
| beyond 45 km | 92,662 | 2.4 % |

Residents who cannot reach a public general hospital without a sea crossing: 175,780.

## By region

| Region | Municipalities | Residents (grid) | Residents (ELSTAT) | Aged 65+ or under 15 | Share beyond 45 minutes | Priority municipalities |
| --- | --- | --- | --- | --- | --- | --- |
| ΠΕΡΙΦΕΡΕΙΑ ΝΟΤΙΟΥ ΑΙΓΑΙΟΥ | 34 | 318,072 | 327,820 | 112,271 | 29.7 % | 0 |
| ΠΕΡΙΦΕΡΕΙΑ ΣΤΕΡΕΑΣ ΕΛΛΑΔΑΣ | 25 | 506,243 | 508,254 | 196,032 | 23.1 % | 3 |
| ΠΕΡΙΦΕΡΕΙΑ ΒΟΡΕΙΟΥ ΑΙΓΑΙΟΥ | 11 | 192,556 | 194,943 | 73,843 | 20.7 % | 0 |
| ΠΕΡΙΦΕΡΕΙΑ ΠΕΛΟΠΟΝΝΗΣΟΥ | 26 | 536,815 | 539,535 | 208,809 | 19.1 % | 1 |
| ΠΕΡΙΦΕΡΕΙΑ ΗΠΕΙΡΟΥ | 18 | 318,656 | 319,991 | 128,339 | 18.3 % | 0 |
| ΠΕΡΙΦΕΡΕΙΑ ΘΕΣΣΑΛΙΑΣ | 25 | 687,388 | 688,255 | 265,986 | 13.2 % | 3 |
| ΠΕΡΙΦΕΡΕΙΑ ΚΡΗΤΗΣ | 24 | 619,580 | 624,408 | 223,426 | 10.5 % | 0 |
| ΠΕΡΙΦΕΡΕΙΑ ΙΟΝΙΩΝ ΝΗΣΩΝ | 11 | 203,000 | 204,532 | 75,716 | 9.3 % | 2 |
| ΠΕΡΙΦΕΡΕΙΑ ΑΝΑΤΟΛΙΚΗΣ ΜΑΚΕΔΟΝΙΑΣ ΚΑΙ ΘΡΑΚΗΣ | 22 | 559,066 | 562,201 | 210,455 | 7.2 % | 2 |
| ΠΕΡΙΦΕΡΕΙΑ ΔΥΤΙΚΗΣ ΕΛΛΑΔΑΣ | 19 | 645,344 | 648,220 | 238,569 | 5.8 % | 0 |
| ΠΕΡΙΦΕΡΕΙΑ ΔΥΤΙΚΗΣ ΜΑΚΕΔΟΝΙΑΣ | 13 | 252,938 | 254,595 | 95,854 | 5.1 % | 0 |
| ΠΕΡΙΦΕΡΕΙΑ ΚΕΝΤΡΙΚΗΣ ΜΑΚΕΔΟΝΙΑΣ | 39 | 1,790,143 | 1,795,669 | 649,325 | 4.3 % | 0 |
| ΠΕΡΙΦΕΡΕΙΑ ΑΤΤΙΚΗΣ | 66 | 3,812,372 | 3,814,064 | 1,313,149 | 2.6 % | 0 |

## Municipalities in the top 10 % under every travel time

A municipality is kept here only if its share of older people and children beyond reach is in the top group under each threshold. One that enters under a single threshold is not kept.

| Municipality | Region | Residents (grid) | Aged 65+ or under 15 | Share beyond 45 minutes | No hospital on its land | Burnt share |
| --- | --- | --- | --- | --- | --- | --- |
| ΔΗΜΟΣ ΣΑΜΟΘΡΑΚΗΣ (0304) | ΠΕΡΙΦΕΡΕΙΑ ΑΝΑΤΟΛΙΚΗΣ ΜΑΚΕΔΟΝΙΑΣ ΚΑΙ ΘΡΑΚΗΣ | 2,566 | 990 | 100 % | 2,566 | 24.2 % |
| ΔΗΜΟΣ ΘΑΣΟΥ (0401) | ΠΕΡΙΦΕΡΕΙΑ ΑΝΑΤΟΛΙΚΗΣ ΜΑΚΕΔΟΝΙΑΣ ΚΑΙ ΘΡΑΚΗΣ | 13,043 | 5,124 | 100 % | 13,043 | 6.1 % |
| ΔΗΜΟΣ ΣΚΙΑΘΟΥ (2501) | ΠΕΡΙΦΕΡΕΙΑ ΘΕΣΣΑΛΙΑΣ | 5,795 | 1,944 | 100 % | 5,795 | 3.4 % |
| ΔΗΜΟΣ ΑΛΟΝΝΗΣΟΥ (2502) | ΠΕΡΙΦΕΡΕΙΑ ΘΕΣΣΑΛΙΑΣ | 3,161 | 1,208 | 100 % | 3,161 | 3.4 % |
| ΔΗΜΟΣ ΣΚΟΠΕΛΟΥ (2503) | ΠΕΡΙΦΕΡΕΙΑ ΘΕΣΣΑΛΙΑΣ | 4,531 | 1,779 | 100 % | 4,531 | 3.4 % |
| ΔΗΜΟΣ ΙΣΤΙΑΙΑΣ - ΑΙΔΗΨΟΥ (2904) | ΠΕΡΙΦΕΡΕΙΑ ΣΤΕΡΕΑΣ ΕΛΛΑΔΑΣ | 19,165 | 8,019 | 100 % | 0 | 17.0 % |
| ΔΗΜΟΣ ΜΑΝΤΟΥΔΙΟΥ - ΛΙΜΝΗΣ - ΑΓΙΑΣ ΑΝΝΑΣ (2907) | ΠΕΡΙΦΕΡΕΙΑ ΣΤΕΡΕΑΣ ΕΛΛΑΔΑΣ | 12,168 | 5,210 | 100 % | 0 | 17.0 % |
| ΔΗΜΟΣ ΣΚΥΡΟΥ (2908) | ΠΕΡΙΦΕΡΕΙΑ ΣΤΕΡΕΑΣ ΕΛΛΑΔΑΣ | 2,942 | 1,139 | 100 % | 2,942 | 17.0 % |
| ΔΗΜΟΣ ΠΑΞΩΝ (3204) | ΠΕΡΙΦΕΡΕΙΑ ΙΟΝΙΩΝ ΝΗΣΩΝ | 2,454 | 980 | 100 % | 2,454 | 3.8 % |
| ΔΗΜΟΣ ΙΘΑΚΗΣ (3401) | ΠΕΡΙΦΕΡΕΙΑ ΙΟΝΙΩΝ ΝΗΣΩΝ | 2,858 | 1,177 | 100 % | 2,858 | 3.0 % |
| ΔΗΜΟΣ ΕΡΜΙΟΝΙΔΑΣ (4104) | ΠΕΡΙΦΕΡΕΙΑ ΠΕΛΟΠΟΝΝΗΣΟΥ | 13,519 | 5,325 | 100 % | 0 | 1.8 % |

The same test on the 6,137 local communities keeps 66 of them; they are listed in the sheet Communities of the workbook.

## Limits

Road times assume a car, free-flowing traffic and the road map as mapped in OpenStreetMap, and a cell whose centre is far from any road is placed on the nearest road. Routes never use a ferry, whose duration the map often does not hold; bridges count as road. Where no road leads to a hospital, as on most islands, the cells count as beyond every threshold and are left out of the mean travel times. Straight-line distances, used when no routing service is available, treat each island or peninsula as its own piece of land instead. Straight-line distances understate the road, above all in the mountains. The hospital file lists hospitals only, not health centres, so it says nothing about primary care. Municipalities and regions carry their official names and codes from the ELSTAT table of the 2021 census by settlement; the grid sums for a municipality can differ from the ELSTAT count where a 1 km square straddles a boundary, above all in dense cities. Statistical offices may adjust small counts on the grid to protect confidentiality, so single cells are approximate even where the totals match the census. The ranking says where the gap is largest; it does not say what to build. That is the next step, where the network of the book learns the need and explains every recommendation.

## Sources

- Eurostat GISCO Local Administrative Units 2021 (Kallikratis and Kleisthenis municipalities): https://gisco-services.ec.europa.eu/distribution/v2/lau/gpkg/LAU_RG_01M_2021_3035.gpkg (retrieved 2026-12-07T17:29:13+00:00, SHA-256 3d7199c0b8804078...)
- Eurostat GISCO NUTS 2021, level 3 (Greek regional units): https://gisco-services.ec.europa.eu/distribution/v2/nuts/geojson/NUTS_RG_01M_2021_4326_LEVL_3.geojson (retrieved 2026-12-07T17:29:15+00:00, SHA-256 554336d416056abc...)
- Eurostat census grid 2021 (1 km), based on the 2021 census of ELSTAT, version 3 (30 May 2026): https://gisco-services.ec.europa.eu/census/2021/Eurostat_Census-GRID_2021_V3.zip (retrieved 2026-12-07T17:29:40+00:00, SHA-256 18a467e3d96b71dd...)
- ELSTAT, digital cartographic data, boundaries of the Kallikratis municipalities for the 2021 Census, drawn from the maps of the Hellenic Army Geographic Service at 1:50,000: https://www.statistics.gr/documents/20181/1194366/DHMOI_2021.zip/55e3ba79-3475-70b8-5f8a-b912eeee389c (retrieved 2026-12-07T17:29:43+00:00, SHA-256 b16817eb6f1a2c25...)
- Eurostat GISCO healthcare services, 2023 edition (hospitals reported by Greece; the reference date is read from the file): https://gisco-services.ec.europa.eu/pub/healthcare/2023/csv/EL.csv (retrieved 2026-12-07T17:29:45+00:00, SHA-256 37edfccff7f15a64...)
- Eurostat GISCO education services 2023 (schools reported by the Greek Ministry of Education): https://gisco-services.ec.europa.eu/pub/education/2023/csv/EL.csv (retrieved 2026-12-07T17:29:46+00:00, SHA-256 48659dd445375248...)
- OpenStreetMap road network of Greece, © OpenStreetMap contributors, ODbL 1.0 (Geofabrik extract), routed by car with OSRM: https://download.geofabrik.de/europe/greece-latest.osm.pbf (retrieved 2026-12-07T17:26:03+00:00, SHA-256 6304295f3fe2be1b...)
- Official lists of health centres of the seven Health Regions (ΥΠΕ) of the Ministry of Health, retrieved 7 December 2026: https://github.com/uomoathens/egsupf/blob/main/data/reference/health-centres-official.xlsx (retrieved 2026-12-07T17:30:55+00:00, SHA-256 5e2217eaa57d25a4...)
- Ministry of Health, public primary health care units: regional surgeries (Περιφερειακά Ιατρεία), list of 11 May 2022, with the multi-purpose regional surgeries (Πολυδύναμα Περιφερειακά Ιατρεία) of the official lists of the 2nd and 5th Health Regions, matched to the settlements and communities of the 2021 census of ELSTAT: https://www.moh.gov.gr/articles/health/dieythynsh-prwtobathmias-frontidas-ygeias/monades-p-f-y-dhmosioy-tomea-tmhma-a/10450-dhmosies-domes-prwtobathmias-frontidas-ygeias-perifereiaka-iatreia-p-i (retrieved 2026-12-07T17:33:20+00:00, SHA-256 7c350326b2152185...)
- THRIVE results (uomoathens/thrive), Phase 3 wildfires: https://raw.githubusercontent.com/uomoathens/thrive/main/results/phase-c/phase-c.xlsx (retrieved 2026-12-07T17:41:43+00:00, SHA-256 62c1eb74e53a10e0...)
- THRIVE results (uomoathens/thrive), Phase 1 Storm Daniel cells: https://raw.githubusercontent.com/uomoathens/thrive/main/results/phase-b/cells.gpkg (retrieved 2026-12-07T17:41:44+00:00, SHA-256 344b7719c8e7e139...)
- ELSTAT, 2021 Population and Housing Census, resident population by settlement (official names and codes of regions, regional units and municipalities): https://www.statistics.gr/documents/20181/17286366/MON_PLI_DHM_OIKISN_2021.xlsx (retrieved 2026-12-07T17:42:03+00:00, SHA-256 7bca25fef57294a7...)
