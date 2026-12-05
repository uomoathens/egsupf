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
- Local administrative units: 6,137, on 533 separate pieces of land (mainland and islands).
- Hospitals: 117 of 272 in the file (filter: public_private in ['PUBLIC'], facility_type in ['ΓΕΝΙΚΑ ΝΟΣΟΚΟΜΕΙΑ']).
- Schools teaching level 1: 4,361 of 12,179 in the file. Records without a level: 2,021.
- Wildfires: burnt share of each regional unit, 2016 to 2026, from THRIVE Phase 3.
- Floods: share of each cell under water in Storm Daniel, from THRIVE Phase 1, for 2,530 cells in Thessaly.

## People far from a general hospital

Distance is measured in a straight line from the centre of each 1 km cell to the nearest public general hospital on the same piece of land. Someone on an island without a hospital has no hospital on their land, whatever the distance across the sea.

| Threshold | Residents aged 65+ or under 15 beyond it | Share of all aged 65+ or under 15 |
| --- | --- | --- |
| 20 km | 572,680 | 15.1 % |
| 30 km | 254,688 | 6.7 % |
| 45 km | 92,710 | 2.4 % |

Residents with no public general hospital on their own piece of land: 197,180.

## Units that rank in the top 10 % under every threshold

A unit is kept here only if its share of older people and children beyond reach is in the top group under each threshold. A unit that enters only under one threshold is not kept.

| Unit | Residents (grid) | Aged 65+ or under 15 | Share beyond 30 km | No hospital on its land | Burnt share of its regional unit |
| --- | --- | --- | --- | --- | --- |
| Κοινότητα Αμμουλιανής (13020102) | 508 | 202 | 100 % | 508 | 0.5 % |
| Κοινότητα Ουρανοπόλεως (13020105) | 798 | 304 | 100 % | 0 | 0.5 % |
| Κοινότητα Κασσανδρείας (13030101) | 3,155 | 1,091 | 100 % | 3,155 | 0.5 % |
| Κοινότητα Αφύτου (13030102) | 1,506 | 485 | 100 % | 1,506 | 0.5 % |
| Κοινότητα Καλάνδρας (13030103) | 778 | 267 | 100 % | 778 | 0.5 % |
| Κοινότητα Καλλιθέας (13030104) | 865 | 276 | 100 % | 865 | 0.5 % |
| Κοινότητα Κασσανδρηνού (13030105) | 378 | 168 | 100 % | 378 | 0.5 % |
| Κοινότητα Κρυοπηγής (13030106) | 593 | 175 | 100 % | 593 | 0.5 % |
| Κοινότητα Νέας Φωκαίας (13030107) | 2,194 | 689 | 100 % | 2,194 | 0.5 % |
| Κοινότητα Φούρκας (13030108) | 977 | 333 | 100 % | 977 | 0.5 % |
| Κοινότητα Χανιώτη (13030201) | 953 | 334 | 100 % | 953 | 0.5 % |
| Κοινότητα Αγίας Παρασκευής (13030202) | 366 | 149 | 100 % | 366 | 0.5 % |
| Κοινότητα Νέας Σκιώνης (13030203) | 711 | 266 | 100 % | 711 | 0.5 % |
| Κοινότητα Παλιουρίου (13030204) | 673 | 249 | 100 % | 673 | 0.5 % |
| Κοινότητα Πευκοχωρίου (13030205) | 2,222 | 697 | 100 % | 2,222 | 0.5 % |
| Κοινότητα Πολυχρόνου (13030206) | 1,222 | 391 | 100 % | 1,222 | 0.5 % |
| Κοινότητα Ορμενίου (03030408) | 348 | 217 | 100 % | 0 | 24.2 % |
| Κοινότητα Πετρωτών (03030410) | 118 | 95 | 100 % | 0 | 24.2 % |
| Ψευδοκοινοτητα Σαμοθρακης (03040000) | 2,566 | 990 | 100 % | 2,566 | 24.2 % |
| Κοινότητα Μικρού Δερείου (03050206) | 1,832 | 572 | 100 % | 0 | 24.2 % |
| Κοινότητα Θάσου (04010001) | 3,344 | 1,246 | 100 % | 3,344 | 6.1 % |
| Κοινότητα Θεολόγου (04010002) | 1,550 | 670 | 100 % | 1,550 | 6.1 % |
| Κοινότητα Καλλιράχης (04010003) | 966 | 396 | 100 % | 966 | 6.1 % |
| Κοινότητα Λιμεναρίων (04010004) | 2,427 | 909 | 100 % | 2,427 | 6.1 % |
| Κοινότητα Μαριών (04010005) | 465 | 189 | 100 % | 465 | 6.1 % |
| Κοινότητα Παναγίας (04010006) | 733 | 284 | 100 % | 733 | 6.1 % |
| Κοινότητα Ποταμιάς (04010007) | 1,259 | 487 | 100 % | 1,259 | 6.1 % |
| Κοινότητα Πρίνου (04010008) | 1,310 | 521 | 100 % | 1,310 | 6.1 % |
| Κοινότητα Ραχωνίου (04010009) | 619 | 266 | 100 % | 619 | 6.1 % |
| Κοινότητα Σωτήρος (04010010) | 370 | 156 | 100 % | 370 | 6.1 % |
| Κοινότητα Κέχρου (01020301) | 979 | 346 | 100 % | 0 | 2.9 % |
| Κοινότητα Αγίας Βαρβάρας (18060102) | 14 | 4 | 100 % | 0 | 0.6 % |
| Κοινότητα Αγίας Παρασκευής (18060103) | 119 | 72 | 100 % | 0 | 0.6 % |
| Κοινότητα Αηδονοχωρίου (18060105) | 66 | 30 | 100 % | 0 | 0.6 % |
| Κοινότητα Αμαράντου (18060106) | 17 | 13 | 100 % | 0 | 0.6 % |
| Κοινότητα Εξοχής (18060110) | 24 | 15 | 100 % | 0 | 0.6 % |
| Κοινότητα Καβασίλων (18060112) | 36 | 23 | 100 % | 0 | 0.6 % |
| Κοινότητα Μελισσόπετρας (18060116) | 27 | 27 | 100 % | 0 | 0.6 % |
| Κοινότητα Μολίστης (18060117) | 38 | 30 | 100 % | 0 | 0.6 % |
| Κοινότητα Μολυβδοσκεπάστου (18060118) | 46 | 15 | 100 % | 0 | 0.6 % |
| and 17 more in the workbook | | | | | |

## Limits

Straight-line distance is shorter than the road, more so in the mountains, so these figures understate how far people really are. The hospital file lists hospitals only, not health centres, so it says nothing about primary care. Schools are placed where the Ministry file places them, and some sit on the centre of their village rather than on the building. Statistical offices may adjust small counts on the grid to protect confidentiality, so single cells are approximate even where the totals match the census. The ranking says where the gap is largest; it does not say what to build. That is the next step, where the network of the book learns the need and explains every recommendation.

## Sources

- Eurostat GISCO Local Administrative Units 2021 (Kallikratis and Kleisthenis municipalities): https://gisco-services.ec.europa.eu/distribution/v2/lau/gpkg/LAU_RG_01M_2021_3035.gpkg (retrieved 2026-12-05T12:27:29+00:00, SHA-256 3d7199c0b8804078...)
- Eurostat GISCO NUTS 2021, level 3 (Greek regional units): https://gisco-services.ec.europa.eu/distribution/v2/nuts/geojson/NUTS_RG_01M_2021_4326_LEVL_3.geojson (retrieved 2026-12-05T12:27:32+00:00, SHA-256 554336d416056abc...)
- Eurostat census grid 2021 (1 km), based on the 2021 census of ELSTAT, version 3 (30 May 2026): https://gisco-services.ec.europa.eu/census/2021/Eurostat_Census-GRID_2021_V3.zip (retrieved 2026-12-05T12:28:04+00:00, SHA-256 18a467e3d96b71dd...)
- Eurostat GISCO healthcare services 2023 (hospitals reported by Greece, reference date 31/12/2023): https://gisco-services.ec.europa.eu/pub/healthcare/2023/csv/EL.csv (retrieved 2026-12-05T12:28:09+00:00, SHA-256 37edfccff7f15a64...)
- Eurostat GISCO education services 2023 (schools reported by the Greek Ministry of Education): https://gisco-services.ec.europa.eu/pub/education/2023/csv/EL.csv (retrieved 2026-12-05T12:28:11+00:00, SHA-256 48659dd445375248...)
- THRIVE results (uomoathens/thrive), Phase 3 wildfires: https://raw.githubusercontent.com/uomoathens/thrive/main/results/phase-c/phase-c.xlsx (retrieved 2026-12-05T12:28:11+00:00, SHA-256 62c1eb74e53a10e0...)
- THRIVE results (uomoathens/thrive), Phase 1 Storm Daniel cells: https://raw.githubusercontent.com/uomoathens/thrive/main/results/phase-b/cells.gpkg (retrieved 2026-12-05T12:28:11+00:00, SHA-256 344b7719c8e7e139...)
