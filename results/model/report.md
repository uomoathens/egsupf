# EGSUPF model step: what makes older people and children live beyond reach, and where a new service would reach most of them

Generated automatically by `egsupf model` from the results of the data step.

## What the network learns

Each of the 31,049 inhabited 1 km cells is a node of a graph, joined to the cells around it on the same piece of land. Following the framework of the book, two graph layers pass information between neighbours, h_i(l+1) = ReLU( sum over j in N(i) of W(l) h_j(l) / sqrt(d_i d_j) + b(l) ), with each cell counted among its own neighbours. For each cell the network learns the share of residents aged 65+ or under 15 within 15 km on the same land who live beyond 45 minutes of a public general hospital. The loss weighs each cell by the number of older people and children around it, L = sum of w_i (prediction_i minus share_i)^2, plus an L2 penalty on the weights (lambda = 0.0001). The priority of each cell is Alloc_i = softmax(W_o h_i + b_o). Every prediction is split exactly into the part each of the 8 features adds, with Shapley values; the largest gap between a prediction and the sum of its parts is 1.6e-15.

## Check on regions the network has not seen

The network is trained again with each of the 13 regions of Greece held out in turn, and judged on the held-out region only. A weighted linear model on the same features, without the graph, is judged the same way.

| Region held out | Cells | Network, weighted R2 | Linear model, weighted R2 |
| --- | --- | --- | --- |
| Attiki (EL30) | 2,048 | -1.134 | -2.676 |
| Voreio Aigaio (EL41) | 1,070 | 0.792 | 0.599 |
| Notio Aigaio (EL42) | 1,753 | 0.926 | 0.685 |
| Kriti (EL43) | 2,848 | 0.829 | 0.615 |
| Anatoliki Makedonia, Thraki (EL51) | 1,997 | 0.699 | 0.611 |
| Kentriki Makedonia (EL52) | 3,528 | 0.766 | 0.323 |
| Dytiki Makedonia (EL53) | 1,238 | 0.584 | 0.207 |
| Ipeiros (EL54) | 2,538 | 0.787 | 0.581 |
| Thessalia (EL61) | 2,530 | 0.794 | 0.529 |
| Ionia Nisia (EL62) | 1,320 | 0.789 | 0.429 |
| Dytiki Ellada (EL63) | 3,428 | 0.725 | 0.536 |
| Sterea Ellada (EL64) | 2,839 | 0.603 | 0.675 |
| Peloponnisos (EL65) | 3,912 | 0.855 | 0.604 |
| All regions, pooled | 31,049 | 0.709 | 0.463 |

The network predicts better than the linear model on regions it has not seen, pooled and in 12 of 13 regions, so passing information between neighbouring cells adds to what each cell knows about itself. A negative R2 means the model does worse on that region than its own average would; in Attiki almost no one lives beyond reach, so there is very little to predict and any error weighs heavily.

## What drives the share beyond reach

Mean absolute Shapley value of each feature over all cells, in percentage points of the share:

| Feature | Mean absolute contribution |
| --- | --- |
| Residents | 0.7 points |
| Share aged 65+ | 0.7 points |
| Share under 15 | 0.3 points |
| Employment rate | 0.5 points |
| Minutes to hospital | 23.2 points |
| Sea crossing needed to reach a hospital | 0.9 points |
| Burnt share of its regional unit | 1.0 points |
| Share under water in Storm Daniel | 0.0 points |

## The 20 places where a new service would reach the most older people and children

These are the units of the plan (`results/plan`), chosen with road times; the network explains each of them.

The network learns a share; the number of people it applies to is counted. Places are therefore chosen by the counted number of residents aged 65+ or under 15 within 15 km who live beyond 45 minutes, one at a time, and every cell within 15 km of a chosen place on the same land is then set aside, so that no two places serve the same people. For each place the network gives its share and the features that raise it most. Choosing places by the predicted share times the counted residents would reach 53 % as many people, because in large towns a small error in a share applies to many residents; this is why the count decides. This is an extension of the framework of the book, whose allocation Alloc_i is still computed and reported for every cell and municipality.

| Rank | Community | Municipality | Aged 65+ or under 15 beyond reach | Share counted | Share predicted | Features that raise it most |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Αιαντείου | Σαλαμίνος | 322 | 2 % | 35 % | Minutes to hospital (sea crossing) |
| 2 | Αγίων Δέκα | Αγίας Βαρβάρας | 5,785 | 48 % | 26 % | Minutes to hospital (42), Residents (514) |
| 3 | Κοκκινομηλέας | Ιστιαίας | 6,572 | 100 % | 99 % | Minutes to hospital (126), Share aged 65+ (50 %) |
| 4 | Ελασσόνος | Ελασσόνος | 3,483 | 47 % | 33 % | Minutes to hospital (45), Residents (242) |
| 5 | Βρασνών | Σταυρού | 5,392 | 100 % | 53 % | Minutes to hospital (55) |
| 6 | Κυνηγού | Χώρας | 5,112 | 98 % | 80 % | Minutes to hospital (65), Burnt share of its regional unit (3.5 %) |
| 7 | Νέου Μοναστηρίου | Δομοκού | 5,822 | 77 % | 28 % | Minutes to hospital (44), Residents (153) |
| 8 | Αλιβερίου | Αλιβερίου | 5,704 | 77 % | 33 % | Minutes to hospital (52), Share under 15 (20 %) |
| 9 | Σκαλοχωρίου | Καλλονής | 5,227 | 100 % | 89 % | Minutes to hospital (76) |
| 10 | Κορώνης | Πάργας | 4,079 | 60 % | 41 % | Minutes to hospital (52) |
| 11 | Θερμησίας | Κρανιδίου | 3,111 | 100 % | 100 % | Minutes to hospital (107), Residents (48) |
| 12 | Κασσανδρείας | Κασσανδρείας | 3,685 | 99 % | 100 % | Minutes to hospital (sea crossing), Employment rate (62 %) |
| 13 | Σαρωνίδος | Καλυβίων Θορικού | 4,641 | 12 % | 4 % | Share under 15 (10 %), Minutes to hospital (30) |
| 14 | Βασιλικών | Λεβαδέων | 141 | 4 % | 3 % | Share aged 65+ (59 %) |
| 15 | Οιτύλου | Γυθείου | 3,014 | 96 % | 88 % | Minutes to hospital (74), Burnt share of its regional unit (3.5 %) |
| 16 | Πέρδικας | Αίγινας | 5,126 | 100 % | 54 % | Minutes to hospital (sea crossing) |
| 17 | Πάρου | Πάρου | 4,043 | 100 % | 91 % | Minutes to hospital (sea crossing), Employment rate (73 %) |
| 18 | Πρίνου | Θάσου | 3,949 | 100 % | 57 % | Minutes to hospital (sea crossing), Share aged 65+ (16 %) |
| 19 | Καλπακίου | Παρακαλάμου | 2,451 | 66 % | 14 % | Minutes to hospital (38) |
| 20 | Κατούνας | Βόνιτσας | 1,995 | 35 % | 42 % | Minutes to hospital (47), Residents (259) |

## Limits

The share and the count come from the census grid and road times, so the network can only be as right as they are. A place on this list is where a service would reach most people; whether a hospital, a health centre or a mobile unit fits there is a decision for the health authorities. Shapley values are computed by setting features to their national median, so they explain each prediction against a typical Greek place: for a place on the mainland, the feature for a sea crossing adds nothing.
