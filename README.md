# Lookout 瞭望台

Live map of planes over Taiwan and ships in the Taiwan Strait, with 24-hour replay and on-time stats for Taiwan airports, airlines and routes.

Site: https://someone7414.github.io/taiwan-lookout/

- `_build/collect.py` runs every 10 minutes (`collect.yml`) and force-pushes a single-commit `data` branch: `live.json`, `history.json` (24 h of snapshots), `fids/DATE.json` (MOTC TDX flight board, kept 70 days), `ref.json`.
- `_build/build.py` generates the static site from the data branch (`pages.yml`, on push and twice a day).
- The browser reads live data straight from `raw.githubusercontent.com/.../data/`.
- Ships appear once a free [aisstream.io](https://aisstream.io) key is saved as the repository secret `AISSTREAM_KEY`.

Sources: ADSB.lol, OpenSky Network, MOTC TDX, OpenFreeMap / OpenStreetMap.
