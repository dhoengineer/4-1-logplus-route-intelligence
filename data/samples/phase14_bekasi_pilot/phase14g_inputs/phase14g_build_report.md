# Phase 14G Dataset Build Report

**SIMULATION ONLY — not company operational data.**

- Source: `pilot_bekasi_multidrop_delivery-v2.csv`
- Locations: 14
- Sessions: 6
- Delivery stops: 25
- Vehicles observed: 4
- Observed route legs including returns: 31
- Directed OD pairs: 182/182
- Median road-detour factor: 1.5334
- Global median observed speed: 10.62 km/h

## Methods and limitations
- Names, coordinates, delivery records, service duration and windows are copied from the supplied simulation scenario.
- Date-only deadlines are normalized to 00:00:00–23:59:59 Asia/Jakarta, following Phase 14E.
- Existing directed route legs use the median observed simulation distance/duration.
- Missing distances use Haversine distance × median observed detour factor.
- Missing durations use estimated distance divided by median observed speed; vehicle-type rows use their type median where available.
- These are estimated synthetic OD values, not OSRM road distances or verified real-world travel times.
- Distance rates use the user-provided simulation assumptions: VEH001 3200, VEH002 3800, VEH003 4800, VEH004 6500 IDR/km.
- Fixed/shift costs and vehicle availability are intentionally blank pending confirmation.

Do not copy these files into `data/processed` or `data/real`.