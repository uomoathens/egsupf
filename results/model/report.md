# EGSUPF model step: what makes older people and children live beyond reach, and where a new service would reach most of them

Generated automatically by `egsupf model` from the results of the data step.

## What the network learns

Each of the 31,049 inhabited 1 km cells is a node of a graph, joined to the cells around it on the same piece of land. Following the framework of the book, two graph layers pass information between neighbours, h_i(l+1) = ReLU( sum over j in N(i) of W(l) h_j(l) / sqrt(d_i d_j) + b(l) ), with each cell counted among its own neighbours. For each cell the network learns the share of residents aged 65+ or under 15 within 15 km on the same land who live beyond 45 minutes of a public general hospital. The loss weighs each cell by the number of older people and children around it, L = sum of w_i (prediction_i minus share_i)^2, plus an L2 penalty on the weights (lambda = 0.0001). The priority of each cell is Alloc_i = softmax(W_o h_i + b_o). Every prediction is split exactly into the part each of the 8 features adds, with Shapley values; the largest gap between a prediction and the sum of its parts is 1.3e-15.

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

The network learns a share; the number of people it applies to is counted. Places are therefore chosen by the counted number of residents aged 65+ or under 15 within 15 km who live beyond 45 minutes, one at a time, and every cell within 15 km of a chosen place on the same land is then set aside, so that no two places serve the same people. For each place the network gives its share and the features that raise it most. Choosing places by the predicted share times the counted residents would reach 34 % as many people, because in large towns a small error in a share applies to many residents; this is why the count decides. This is an extension of the framework of the book, whose allocation Alloc_i is still computed and reported for every cell and municipality.

| Rank | Community | Municipality | Aged 65+ or under 15 beyond reach | Share counted | Share predicted | Features that raise it most |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Μοιρών | Μοιρών | 7,572 | 57 % | 29 % | Minutes to hospital (41), Burnt share of its regional unit (0.4 %) |
| 2 | Καμαρίων | Ιστιαίας | 7,504 | 100 % | 99 % | Minutes to hospital (133) |
| 3 | Κλήματος | Μοιρών | 7,265 | 92 % | 65 % | Minutes to hospital (61), Burnt share of its regional unit (0.4 %) |
| 4 | Αλιβερίου | Αλιβερίου | 7,081 | 80 % | 37 % | Minutes to hospital (51), Share under 15 (14 %) |
| 5 | Χανδρινού | Χώρας | 6,996 | 88 % | 59 % | Minutes to hospital (57) |
| 6 | Γλύφας | Στυλίδος | 6,991 | 100 % | 71 % | Minutes to hospital (70) |
| 7 | Φίλιας | Καλλονής | 6,711 | 100 % | 86 % | Minutes to hospital (72), Residents (387) |
| 8 | Αρκίτσας | Αταλάντης | 6,614 | 100 % | 56 % | Minutes to hospital (58), Residents (14) |
| 9 | Βρυσιών | Φαρσάλων | 6,401 | 84 % | 44 % | Minutes to hospital (49), Residents (299) |
| 10 | Μαργαριτίου | Ηγουμενίτσης | 6,333 | 83 % | 51 % | Minutes to hospital (55), Residents (32) |
| 11 | Κερατέας | Κερατέας | 6,003 | 19 % | 13 % | Minutes to hospital (40), Share aged 65+ (23 %) |
| 12 | Αρέθουσας | Σταυρού | 5,719 | 94 % | 67 % | Minutes to hospital (63), Residents (359) |
| 13 | Νέων Κερδυλίων | Ροδολίβους | 5,687 | 85 % | 38 % | Minutes to hospital (50) |
| 14 | Φούρνων | Κρανιδίου | 5,670 | 100 % | 93 % | Minutes to hospital (79), Share aged 65+ (31 %) |
| 15 | Ναρθακίου | Φαρσάλων | 5,568 | 98 % | 75 % | Minutes to hospital (72), Share aged 65+ (41 %) |
| 16 | Λεύκης | Κυπαρισσίας | 5,352 | 61 % | 34 % | Minutes to hospital (50) |
| 17 | Αζώρου | Ελασσόνος | 5,350 | 96 % | 76 % | Minutes to hospital (64), Residents (46) |
| 18 | Αμελάντων | Μαντουδίου | 5,329 | 100 % | 98 % | Minutes to hospital (117), Residents (4) |
| 19 | Πολυχρόνου | Κασσανδρείας | 5,299 | 100 % | 100 % | Minutes to hospital (sea crossing), Employment rate (64 %) |
| 20 | Λαυρεωτικής | Κερατέας | 5,271 | 52 % | 47 % | Minutes to hospital (64), Share under 15 (67 %) |

## Limits

The share and the count come from the census grid and road times, so the network can only be as right as they are. A place on this list is where a service would reach most people; whether a hospital, a health centre or a mobile unit fits there is a decision for the health authorities. Shapley values are computed by setting features to their national median, so they explain each prediction against a typical Greek place: for a place on the mainland, the feature for a sea crossing adds nothing.
