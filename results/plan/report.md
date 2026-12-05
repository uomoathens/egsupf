# EGSUPF plan: where new health units would bring the most older people and children within 45 minutes of care

Generated automatically by `egsupf plan` inside the data step, with the same road network and routing service.

## The question

319,564 residents aged 65+ or under 15 live more than 45 minutes by road from a public general hospital, or on land without one. If the health system could open a number of new units able to give first care (a health centre with emergency cover, an extended rural surgery or a mobile unit), where should they go so that as many of these people as possible are brought within 45 minutes?

## How the places are chosen

Candidate places are inhabited squares with at least 20 residents; in every block of 5 by 5 km the one with the most people beyond reach around it is kept, so that candidates cover the whole country, and the 1,500 best of these are tested. For each candidate the routing service computes the time by road to every square beyond reach within 75 km on the same land, and the candidate covers the squares it can reach within 45 minutes. Units are then added one at a time, each where it brings the most people not yet covered. This greedy method is guaranteed to reach at least 63 % of the best possible total for the same number of units, and in practice comes close to it.

## The plan

With 20 units, 149,754 of the 319,564 older people and children beyond reach (46.9 %) would be within 45 minutes.

| Unit | Place | Municipality | Regional unit | People brought within reach | Of whom aged 65+ | Cumulative share |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Αιαντείου | Σαλαμίνος | Peiraias, Nisoi | 14,356 | 9,594 | 4.5 % |
| 2 | Αγίων Δέκα | Αγίας Βαρβάρας | Irakleio | 11,816 | 7,747 | 8.2 % |
| 3 | Κοκκινομηλέας | Ιστιαίας | Evvoia | 10,918 | 8,316 | 11.6 % |
| 4 | Ελασσόνος | Ελασσόνος | Larisa | 9,512 | 7,715 | 14.6 % |
| 5 | Βρασνών | Σταυρού | Thessaloniki | 9,427 | 6,857 | 17.5 % |
| 6 | Κυνηγού | Χώρας | Lakonia, Messinia | 9,155 | 7,098 | 20.4 % |
| 7 | Νέου Μοναστηρίου | Δομοκού | Fthiotida | 8,006 | 5,629 | 22.9 % |
| 8 | Αλιβερίου | Αλιβερίου | Evvoia | 7,911 | 5,552 | 25.4 % |
| 9 | Σκαλοχωρίου | Καλλονής | Lesvos, Limnos | 7,813 | 5,380 | 27.8 % |
| 10 | Κορώνης | Πάργας | Arta, Preveza | 7,070 | 5,310 | 30.0 % |
| 11 | Θερμησίας | Κρανιδίου | Argolida, Arkadia | 6,514 | 4,182 | 32.1 % |
| 12 | Κασσανδρείας | Κασσανδρείας | Chalkidiki | 6,184 | 3,393 | 34.0 % |
| 13 | Σαρωνίδος | Καλυβίων Θορικού | Anatoliki Attiki | 6,007 | 4,093 | 35.9 % |
| 14 | Βασιλικών | Λεβαδέων | Voiotia | 5,909 | 4,122 | 37.7 % |
| 15 | Οιτύλου | Γυθείου | Lakonia, Messinia | 5,379 | 3,800 | 39.4 % |
| 16 | Πέρδικας | Αίγινας | Peiraias, Nisoi | 5,126 | 3,580 | 41.0 % |
| 17 | Πάρου | Πάρου | Andros, Thira, Kea, Milos, Mykonos, Naxos, Paros,  Syros, Tinos | 5,101 | 2,777 | 42.6 % |
| 18 | Πρίνου | Θάσου | Thasos, Kavala | 4,752 | 3,093 | 44.1 % |
| 19 | Καλπακίου | Παρακαλάμου | Ioannina | 4,611 | 3,763 | 45.6 % |
| 20 | Κατούνας | Βόνιτσας | Aitoloakarnania | 4,187 | 3,080 | 46.9 % |

## Who is left

74,335 of the people beyond reach live on islands or peninsulas without a hospital. A unit placed on such land helps only its own residents, so small islands rarely enter the plan; for them the answer is a unit on the island itself, a planned sea or air transfer, or both, and the workbook lists them in the sheet Islands.

## Limits

Times are by car in free-flowing traffic on OpenStreetMap roads. A unit gives first care; serious cases still need a hospital, so the plan shortens the time to first care, not to surgery. Staff, buildings and cost are not in the model; the plan shows where a unit would reach most people, and the decision on what to open stays with the health authorities.
