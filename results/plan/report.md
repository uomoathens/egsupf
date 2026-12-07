# EGSUPF plan: where new health units would bring the most older people and children within 45 minutes of care

Generated automatically by `egsupf plan` inside the data step, with the same road network and routing service.

## The question

318,782 residents aged 65+ or under 15 live more than 45 minutes by road from a public general hospital, or on land without one. If the health system could open a number of new units able to give first care (a health centre with emergency cover, an extended rural surgery or a mobile unit), where should they go so that as many of these people as possible are brought within 45 minutes?

## How the places are chosen

Candidate places are inhabited squares with at least 20 residents; in every block of 5 by 5 km that has people beyond reach within 75 km, the square with the most such people around it is kept, so that candidates cover the whole country, and all 4,496 of them are tested. For each candidate the routing service computes the time by road to every square beyond reach within 75 km, never by ferry, and the candidate covers the squares it can reach within 45 minutes. Units are then added one at a time, each where it brings the most people not yet covered. This greedy method is guaranteed to reach at least 63 % of the best possible total for the same number of units, and in practice comes close to it.

## The plan

With 20 units, 151,570 of the 318,782 older people and children beyond reach (47.5 %) would be within 45 minutes.

| Unit | Place | Municipality | Regional unit | People brought within reach | Of whom aged 65+ | Cumulative share |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Αιαντείου | Σαλαμίνος | Peiraias, Nisoi | 14,356 | 9,594 | 4.5 % |
| 2 | Αγίων Δέκα | Αγίας Βαρβάρας | Irakleio | 11,816 | 7,747 | 8.2 % |
| 3 | Κοκκινομηλέας | Ιστιαίας | Evvoia | 10,918 | 8,316 | 11.6 % |
| 4 | Καλλιθέας | Χώρας | Lakonia, Messinia | 9,687 | 7,514 | 14.7 % |
| 5 | Ελασσόνος | Ελασσόνος | Larisa | 9,671 | 7,847 | 17.7 % |
| 6 | Βρασνών | Σταυρού | Thessaloniki | 9,633 | 7,033 | 20.7 % |
| 7 | Νέου Μοναστηρίου | Δομοκού | Fthiotida | 8,012 | 5,635 | 23.2 % |
| 8 | Σκαλοχωρίου | Καλλονής | Lesvos, Limnos | 7,991 | 5,510 | 25.7 % |
| 9 | Αλιβερίου | Αλιβερίου | Evvoia | 7,866 | 5,529 | 28.2 % |
| 10 | Θερμησίας | Κρανιδίου | Argolida, Arkadia | 7,306 | 4,717 | 30.5 % |
| 11 | Σπαθαραίων | Ηγουμενίτσης | Thesprotia | 7,050 | 5,290 | 32.7 % |
| 12 | Μώλου | Αγίου Κωνσταντίνου | Fthiotida | 6,296 | 4,357 | 34.7 % |
| 13 | Καλυβίων Θορικού | Καλυβίων Θορικού | Anatoliki Attiki | 6,010 | 4,096 | 36.6 % |
| 14 | Νέας Φωκαίας | Κασσανδρείας | Chalkidiki | 5,680 | 3,130 | 38.4 % |
| 15 | Πέρδικας | Αίγινας | Peiraias, Nisoi | 5,372 | 3,750 | 40.0 % |
| 16 | Οιτύλου | Γυθείου | Lakonia, Messinia | 5,143 | 3,737 | 41.7 % |
| 17 | Πάρου | Πάρου | Andros, Thira, Kea, Milos, Mykonos, Naxos, Paros,  Syros, Tinos | 5,101 | 2,777 | 43.3 % |
| 18 | Πρίνου | Θάσου | Thasos, Kavala | 4,752 | 3,093 | 44.8 % |
| 19 | Καλπακίου | Παρακαλάμου | Ioannina | 4,611 | 3,763 | 46.2 % |
| 20 | Μαχαιρά | Αστακού | Aitoloakarnania | 4,299 | 3,154 | 47.5 % |

## First care within 30 minutes

The plan above counts only hospitals as care. Version 0.12.0 also plans for first care: a square is already served when a Health Centre or a public general hospital is within 30 minutes by road, using the Health Centres of the official lists in the regions that passed the check against ELSTAT. In those regions 114,952 older people and children live beyond 30 minutes of first care. With 20 new units placed the same way, 34,162 of them (29.7 %) would be brought within reach. The units are in the sheet Plan first care of the workbook.

| Unit | Place | Municipality | Regional unit | People brought within reach | Cumulative share |
| --- | --- | --- | --- | --- | --- |
| 1 | Θεολόγου | Ψαχνών | Evvoia | 4,029 | 3.5 % |
| 2 | Νέας Κορώνης | Μεσσήνης | Lakonia, Messinia | 2,639 | 5.8 % |
| 3 | Αντιμαχείας | Κω | Kalymnos, Karpathos, Kasos, Kos, Rodos | 2,547 | 8.0 % |
| 4 | Τριφυλλίου | Αλεξανδρούπολης | Evros | 2,314 | 10.0 % |
| 5 | Νέων Ρόδων | Ιερισσού | Chalkidiki | 2,300 | 12.0 % |
| 6 | Γενναδίου | Ρόδου | Kalymnos, Karpathos, Kasos, Kos, Rodos | 1,646 | 13.5 % |
| 7 | Λόφου | Ελασσόνος | Larisa | 1,614 | 14.9 % |
| 8 | Μεσοχωρίων | Καρύστου | Evvoia | 1,602 | 16.3 % |
| 9 | Μεταξάδων | Διδυμοτείχου | Evros | 1,448 | 17.5 % |
| 10 | Σπετσων | Σπετσων | Peiraias, Nisoi | 1,418 | 18.8 % |
| 11 | Καλάμου | Μαρκοπούλου Ωρωπού | Anatoliki Attiki | 1,365 | 19.9 % |
| 12 | Ορεινής | Πλατάνου | Ileia | 1,357 | 21.1 % |
| 13 | Βλαχέρνης | Τριπόλεως | Argolida, Arkadia | 1,302 | 22.3 % |
| 14 | Νέου Αργυρίου | Ραπτοπούλου | Evrytania | 1,268 | 23.4 % |
| 15 | Σταυροχωρίου | Ιεράπετρας | Lasithi | 1,263 | 24.5 % |
| 16 | Πορου | Πορου | Peiraias, Nisoi | 1,228 | 25.5 % |
| 17 | Συκέας | Νέου Μαρμαρά | Chalkidiki | 1,227 | 26.6 % |
| 18 | Ακραιφνίου | Ορχομενού | Voiotia | 1,222 | 27.7 % |
| 19 | Αλοννησου | Αλοννησου | Magnisia, Sporades | 1,208 | 28.7 % |
| 20 | Καλλιθέας | Ερατεινής | Fokida | 1,165 | 29.7 % |

## Who is left

66,943 of the people beyond reach live where no road leads to a hospital, mostly on islands. A unit there helps only the people it can reach by road, so small islands rarely enter the plan; for them the answer is a unit on the island itself, a planned sea or air transfer, or both, and the workbook lists them in the sheet Islands.

## Limits

Times are by car in free-flowing traffic on OpenStreetMap roads. A unit gives first care; serious cases still need a hospital, so the plan shortens the time to first care, not to surgery. Staff, buildings and cost are not in the model; the plan shows where a unit would reach most people, and the decision on what to open stays with the health authorities.
