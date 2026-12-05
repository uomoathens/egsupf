# EGSUPF model step: what makes older people and children live beyond reach, and where a new service would reach most of them

Generated automatically by `egsupf model` from the results of the data step.

## What the network learns

Each of the 31,049 inhabited 1 km cells is a node of a graph, joined to the cells around it on the same piece of land. Following the framework of the book, two graph layers pass information between neighbours, h_i(l+1) = ReLU( sum over j in N(i) of W(l) h_j(l) / sqrt(d_i d_j) + b(l) ), with each cell counted among its own neighbours. For each cell the network learns the share of residents aged 65+ or under 15 within 15 km on the same land who live beyond 30 km of a public general hospital. The loss weighs each cell by the number of older people and children around it, L = sum of w_i (prediction_i minus share_i)^2, plus an L2 penalty on the weights (lambda = 0.0001). The priority of each cell is Alloc_i = softmax(W_o h_i + b_o). Every prediction is split exactly into the part each of the 8 features adds, with Shapley values; the largest gap between a prediction and the sum of its parts is 2.4e-15.

## Check on regions the network has not seen

The network is trained again with each of the 13 regions of Greece held out in turn, and judged on the held-out region only. A weighted linear model on the same features, without the graph, is judged the same way.

| Region held out | Cells | Network, weighted R2 | Linear model, weighted R2 |
| --- | --- | --- | --- |
| Attiki (EL30) | 2,048 | 0.912 | 0.261 |
| Voreio Aigaio (EL41) | 1,070 | 0.906 | 0.563 |
| Notio Aigaio (EL42) | 1,753 | 0.993 | 0.960 |
| Kriti (EL43) | 2,848 | 0.892 | 0.542 |
| Anatoliki Makedonia, Thraki (EL51) | 1,997 | 0.849 | 0.640 |
| Kentriki Makedonia (EL52) | 3,528 | 0.859 | 0.458 |
| Dytiki Makedonia (EL53) | 1,238 | 0.798 | 0.097 |
| Ipeiros (EL54) | 2,538 | 0.874 | 0.549 |
| Thessalia (EL61) | 2,530 | 0.867 | 0.447 |
| Ionia Nisia (EL62) | 1,320 | 0.882 | 0.567 |
| Dytiki Ellada (EL63) | 3,428 | 0.688 | 0.308 |
| Sterea Ellada (EL64) | 2,839 | 0.924 | 0.555 |
| Peloponnisos (EL65) | 3,912 | 0.874 | 0.535 |
| All regions, pooled | 31,049 | 0.898 | 0.557 |

The network predicts better than the linear model on regions it has not seen, pooled and in 13 of 13 regions, so passing information between neighbouring cells adds to what each cell knows about itself. A negative R2 means the model does worse on that region than its own average would; in Attiki almost no one lives beyond reach, so there is very little to predict and any error weighs heavily.

## What drives the share beyond reach

Mean absolute Shapley value of each feature over all cells, in percentage points of the share:

| Feature | Mean absolute contribution |
| --- | --- |
| Residents | 0.3 points |
| Share aged 65+ | 0.2 points |
| Share under 15 | 0.1 points |
| Employment rate | 0.1 points |
| Minutes to hospital | 22.5 points |
| Sea crossing needed to reach a hospital | 4.0 points |
| Burnt share of its regional unit | 0.5 points |
| Share under water in Storm Daniel | 0.0 points |

## The 20 places where a new service would reach the most older people and children

These are the units of the plan (`results/plan`), chosen with road times; the network explains each of them.

The network learns a share; the number of people it applies to is counted. Places are therefore chosen by the counted number of residents aged 65+ or under 15 within 15 km who live beyond 30 km, one at a time, and every cell within 15 km of a chosen place on the same land is then set aside, so that no two places serve the same people. For each place the network gives its share and the features that raise it most. Choosing places by the predicted share times the counted residents would reach 139 % as many people, because in large towns a small error in a share applies to many residents; this is why the count decides. This is an extension of the framework of the book, whose allocation Alloc_i is still computed and reported for every cell and municipality.

| Rank | Community | Municipality | Aged 65+ or under 15 beyond reach | Share counted | Share predicted | Features that raise it most |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Αιαντείου | Σαλαμίνος | 14,356 | 100 % | 99 % | Minutes to hospital (sea crossing) |
| 2 | Αγίων Δέκα | Αγίας Βαρβάρας | 6,653 | 55 % | 39 % | Minutes to hospital (29) |
| 3 | Κοκκινομηλέας | Ιστιαίας | 6,572 | 100 % | 100 % | Minutes to hospital (56), Share aged 65+ (50 %) |
| 4 | Ελασσόνος | Ελασσόνος | 6,685 | 91 % | 61 % | Minutes to hospital (34), Residents (242) |
| 5 | Βρασνών | Σταυρού | 4,651 | 86 % | 85 % | Minutes to hospital (39) |
| 6 | Κυνηγού | Χώρας | 2,818 | 54 % | 60 % | Minutes to hospital (34) |
| 7 | Νέου Μοναστηρίου | Δομοκού | 4,982 | 65 % | 59 % | Minutes to hospital (35), Residents (153) |
| 8 | Αλιβερίου | Αλιβερίου | 402 | 5 % | 12 % | Minutes to hospital (27), Residents (20) |
| 9 | Σκαλοχωρίου | Καλλονής | 5,227 | 100 % | 100 % | Minutes to hospital (45), Residents (259) |
| 10 | Κορώνης | Πάργας | 5,517 | 82 % | 73 % | Minutes to hospital (38) |
| 11 | Θερμησίας | Κρανιδίου | 3,111 | 100 % | 100 % | Minutes to hospital (53), Share under 15 (6 %) |
| 12 | Κασσανδρείας | Κασσανδρείας | 3,734 | 100 % | 97 % | Minutes to hospital (sea crossing) |
| 13 | Σαρωνίδος | Καλυβίων Θορικού | 614 | 2 % | 1 % | none above 0.5 points |
| 14 | Βασιλικών | Λεβαδέων | 3 | 0 % | 1 % | none above 0.5 points |
| 15 | Οιτύλου | Γυθείου | 2,785 | 89 % | 92 % | Minutes to hospital (42), Burnt share of its regional unit (3.5 %) |
| 16 | Πέρδικας | Αίγινας | 5,126 | 100 % | 97 % | Minutes to hospital (sea crossing) |
| 17 | Πάρου | Πάρου | 4,043 | 100 % | 94 % | Minutes to hospital (sea crossing) |
| 18 | Πρίνου | Θάσου | 3,949 | 100 % | 93 % | Minutes to hospital (sea crossing) |
| 19 | Καλπακίου | Παρακαλάμου | 1,794 | 48 % | 30 % | Minutes to hospital (29), Burnt share of its regional unit (0.6 %) |
| 20 | Κατούνας | Βόνιτσας | 4,056 | 71 % | 62 % | Minutes to hospital (33), Residents (259) |

## Limits

The share and the count come from the census grid and road times, so the network can only be as right as they are. A place on this list is where a service would reach most people; whether a hospital, a health centre or a mobile unit fits there is a decision for the health authorities. Shapley values are computed by setting features to their national median, so they explain each prediction against a typical Greek place: for a place on the mainland, the feature for a sea crossing adds nothing.
