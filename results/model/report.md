# EGSUPF model step: what makes older people and children live beyond reach, and where a new service would reach most of them

Generated automatically by `egsupf model` from the results of the data step.

## What the network learns

Each of the 31,049 inhabited 1 km cells is a node of a graph, joined to the cells around it on the same piece of land. Following the framework of the book, two graph layers pass information between neighbours, h_i(l+1) = ReLU( sum over j in N(i) of W(l) h_j(l) / sqrt(d_i d_j) + b(l) ), with each cell counted among its own neighbours. For each cell the network learns the share of residents aged 65+ or under 15 within 15 km on the same land who live beyond 45 minutes of a public general hospital. The loss weighs each cell by the number of older people and children around it, L = sum of w_i (prediction_i minus share_i)^2, plus an L2 penalty on the weights (lambda = 0.0001). The priority of each cell is Alloc_i = softmax(W_o h_i + b_o). Every prediction is split exactly into the part each of the 8 features adds, with Shapley values; the largest gap between a prediction and the sum of its parts is 1.2e-15.

## Check on regions the network has not seen

The network is trained again with each of the 13 regions of Greece held out in turn, and judged on the held-out region only. A weighted linear model on the same features, without the graph, is judged the same way.

| Region held out | Cells | Network, weighted R2 | Linear model, weighted R2 |
| --- | --- | --- | --- |
| Attiki (EL30) | 2,048 | 0.766 | 0.204 |
| Voreio Aigaio (EL41) | 1,070 | 0.805 | 0.587 |
| Notio Aigaio (EL42) | 1,753 | 0.989 | 0.955 |
| Kriti (EL43) | 2,848 | 0.826 | 0.604 |
| Anatoliki Makedonia, Thraki (EL51) | 1,997 | 0.817 | 0.694 |
| Kentriki Makedonia (EL52) | 3,528 | 0.779 | 0.371 |
| Dytiki Makedonia (EL53) | 1,238 | 0.601 | 0.218 |
| Ipeiros (EL54) | 2,538 | 0.788 | 0.534 |
| Thessalia (EL61) | 2,530 | 0.799 | 0.510 |
| Ionia Nisia (EL62) | 1,320 | 0.802 | 0.473 |
| Dytiki Ellada (EL63) | 3,428 | 0.710 | 0.493 |
| Sterea Ellada (EL64) | 2,839 | 0.685 | 0.666 |
| Peloponnisos (EL65) | 3,912 | 0.851 | 0.588 |
| All regions, pooled | 31,049 | 0.823 | 0.598 |

The network predicts better than the linear model on regions it has not seen, pooled and in 13 of 13 regions, so passing information between neighbouring cells adds to what each cell knows about itself. A negative R2 means the model does worse on that region than its own average would; in Attiki almost no one lives beyond reach, so there is very little to predict and any error weighs heavily.

## What drives the share beyond reach

Mean absolute Shapley value of each feature over all cells, in percentage points of the share:

| Feature | Mean absolute contribution |
| --- | --- |
| Residents | 0.5 points |
| Share aged 65+ | 0.5 points |
| Share under 15 | 0.3 points |
| Employment rate | 0.3 points |
| Minutes to hospital | 22.2 points |
| Sea crossing needed to reach a hospital | 0.8 points |
| Burnt share of its regional unit | 0.8 points |
| Share under water in Storm Daniel | 0.0 points |

## The 20 places where a new service would reach the most older people and children

These are the units of the plan (`results/plan`), chosen with road times; the network explains each of them.

The network learns a share; the number of people it applies to is counted. Places are therefore chosen by the counted number of residents aged 65+ or under 15 within 15 km who live beyond 45 minutes, one at a time, and every cell within 15 km of a chosen place on the same land is then set aside, so that no two places serve the same people. For each place the network gives its share and the features that raise it most. Choosing places by the predicted share times the counted residents would reach 58 % as many people, because in large towns a small error in a share applies to many residents; this is why the count decides. This is an extension of the framework of the book, whose allocation Alloc_i is still computed and reported for every cell and municipality.

| Rank | Community | Municipality | Aged 65+ or under 15 beyond reach | Share counted | Share predicted | Features that raise it most |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Αιαντείου | Σαλαμίνος | 14,356 | 100 % | 99 % | Minutes to hospital (sea crossing), Sea crossing needed to reach a hospital |
| 2 | Αγίων Δέκα | Αγίας Βαρβάρας | 5,785 | 48 % | 24 % | Minutes to hospital (42), Residents (514) |
| 3 | Κοκκινομηλέας | Ιστιαίας | 6,572 | 100 % | 98 % | Minutes to hospital (126), Share aged 65+ (50 %) |
| 4 | Καλλιθέας | Χώρας | 5,860 | 98 % | 79 % | Minutes to hospital (65), Burnt share of its regional unit (3.5 %) |
| 5 | Ελασσόνος | Ελασσόνος | 3,733 | 49 % | 33 % | Minutes to hospital (46), Residents (30) |
| 6 | Βρασνών | Σταυρού | 5,387 | 100 % | 50 % | Minutes to hospital (53), Residents (203) |
| 7 | Νέου Μοναστηρίου | Δομοκού | 5,807 | 75 % | 27 % | Minutes to hospital (43) |
| 8 | Σκαλοχωρίου | Καλλονής | 5,152 | 100 % | 92 % | Minutes to hospital (75) |
| 9 | Αλιβερίου | Αλιβερίου | 5,275 | 78 % | 36 % | Minutes to hospital (55), Employment rate (50 %) |
| 10 | Θερμησίας | Κρανιδίου | 2,845 | 100 % | 96 % | Minutes to hospital (111), Residents (27) |
| 11 | Σπαθαραίων | Ηγουμενίτσης | 4,283 | 62 % | 33 % | Minutes to hospital (47) |
| 12 | Μώλου | Αγίου Κωνσταντίνου | 620 | 9 % | 5 % | Employment rate (59 %) |
| 13 | Καλυβίων Θορικού | Καλυβίων Θορικού | 4,844 | 9 % | 2 % | none above 0.5 points |
| 14 | Νέας Φωκαίας | Κασσανδρείας | 3,159 | 84 % | 100 % | Minutes to hospital (sea crossing), Sea crossing needed to reach a hospital |
| 15 | Πέρδικας | Αίγινας | 5,126 | 100 % | 98 % | Minutes to hospital (sea crossing), Sea crossing needed to reach a hospital |
| 16 | Οιτύλου | Γυθείου | 2,854 | 100 % | 86 % | Minutes to hospital (72), Burnt share of its regional unit (3.5 %) |
| 17 | Πάρου | Πάρου | 4,043 | 100 % | 97 % | Minutes to hospital (sea crossing), Sea crossing needed to reach a hospital |
| 18 | Πρίνου | Θάσου | 3,949 | 100 % | 97 % | Minutes to hospital (sea crossing), Sea crossing needed to reach a hospital |
| 19 | Καλπακίου | Παρακαλάμου | 2,451 | 66 % | 15 % | Minutes to hospital (38) |
| 20 | Μαχαιρά | Αστακού | 2,352 | 37 % | 22 % | Minutes to hospital (41) |

## Limits

The share and the count come from the census grid and road times, so the network can only be as right as they are. A place on this list is where a service would reach most people; whether a hospital, a health centre or a mobile unit fits there is a decision for the health authorities. Shapley values are computed by setting features to their national median, so they explain each prediction against a typical Greek place: for a place on the mainland, the feature for a sea crossing adds nothing.
