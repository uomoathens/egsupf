# EGSUPF disaster mode: who loses the road to a hospital when a flood or a wildfire returns

Generated automatically by the workflow `data`, with the same road network as the rest of EGSUPF.

## How it is made

Floods come from [THRIVE](https://github.com/uomoathens/thrive), which reads the Copernicus EMS activation EMSR692 of Storm Daniel. Wildfires come from the burnt areas mapped by the European Forest Fire Information System (Copernicus EFFIS). For each event every road segment of OpenStreetMap whose middle or ends lie inside the affected area is closed in the routing service (speed 0), except bridges and tunnels, and the closure is checked by routing across closed roads before any result is kept. Hospitals inside the area are taken out. For every inhabited square within 40 km of the area, the time by road to the nearest open public general hospital is computed with and without the event, never by ferry.

## Results

| Event | Definition | Area (km²) | Roads closed (km) | Hospitals inside | Older people and children inside the area | Cut off from every hospital by road, outside the area | Pushed beyond 45 minutes | Delayed by 10+ minutes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Storm Daniel flood, Thessaly, September 2023 | Observed standing water | 926 | 4,691 | 0 | 13,151 | 12,240 | 25,542 | 31,643 |
| Storm Daniel flood, Thessaly, September 2023 | Observed water and flood traces | 1,539 | 8,188 | 0 | 23,635 | 21,355 | 26,680 | 36,803 |
| Storm Daniel flood, Thessaly, September 2023 | Copernicus maximum water extent | 1,013 | 4,707 | 0 | 13,829 | 12,984 | 25,412 | 31,513 |
| Wildfire of North Evia, August 2021 | Burnt area mapped by Copernicus EFFIS | 520 | 2,367 | 0 | 3,658 | 7,897 | 0 | 0 |
| Wildfire of Evros, August 2023 | Burnt area mapped by Copernicus EFFIS | 966 | 2,199 | 0 | 964 | 318 | 1,912 | 2,466 |
| Wildfire of Rhodes, July 2023 | Burnt area mapped by Copernicus EFFIS | 187 | 482 | 0 | 487 | 429 | 0 | 150 |
| Wildfire of North-East Attica, August 2024 | Burnt area mapped by Copernicus EFFIS | 110 | 470 | 0 | 3,158 | 3,033 | 2,538 | 1,415 |

## Limits

Each event is the one mapped by satellite; a new flood or fire will not follow the same line. Roads are closed inside the mapped area, not where they were damaged, and bridges and tunnels stay open. During a wildfire roads are closed while it burns and reopen after it, so the fire results describe the days of the fire. Times assume free-flowing traffic on the roads that stay open.
