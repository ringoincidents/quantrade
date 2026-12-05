# QT-CL-26-04 — synthetic-only native workspace candidate

Adapted from the user-provided QT-CL-26-02.zip (SHA256 cc69df797bb533edaea0c0db84d0e585e4ced5a71bdec8d5596cb02b002ea049; all 19 listed file hashes matched). Preserves the original event-sourced Store, research commands, SQLite and interface. Imports the repository's actual Vault indicator functions and workstation chart_spec, not an excerpt. KLineChart 10.1.1 is a candidate only. Synthetic calendar and fixture remain; this workspace does not use the live Vault selector. No inference, account, trade or production access. Use a new v0.3 DB: old v0.2 session hashes and semantics must not be silently reinterpreted. UI uses programmatic locked overlays, not full native freeform editing. Renderer rebuilt per response; viewport preservation is not yet guaranteed.

From repo root, with this directory at verification/chart-lab-native, run on an isolated host:

```
export PYTHONPATH="$PWD:$PWD/research/market_data_vault"
cd verification/chart-lab-native
npm install --package-lock-only --ignore-scripts --no-audit --no-fund
npm ci --ignore-scripts --no-audit --no-fund
npm run build
python -m unittest -v test_engine
npm run test:browser
python server.py --db sessions-v03.sqlite --port 8765
```

Open http://127.0.0.1:8765 on the same machine. Browser test needs installed Chrome/Chromium. Do not deploy or expose this prototype. Full SBOM, independent acceptance, authentic data rights/calendar, actual auth, real mobile hardware, full regression, local or external AI and final renderer selection remain gated. Previous v0.2 browser tests used a shim; this candidate has an actual HTTP test. CI native data + renderer seam: https://github.com/ringoincidents/quantrade/actions/runs/47470910181 (separate from full workspace tests).
