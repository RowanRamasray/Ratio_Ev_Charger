# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A Home Assistant **custom integration** (distributed via HACS, not HA core) for Ratio EV Chargers. It talks to the Ratio cloud: authentication is replicated from the mobile app via AWS Cognito (SRP), and charger data comes from an AWS API Gateway REST API. There is no test suite in this repo.

## Commands

- CI runs on push/PR/schedule: `hassfest` (manifest/platform validation, `.github/workflows/hassfest.yaml`) and HACS validation (`.github/workflows/hacs.yml`). Both need the manifest and platform files to be well-formed; run syntax checks with `python -m py_compile custom_components/ratio_ev_charger/*.py`.
- Run hassfest locally before pushing: `docker run --rm -v <repo>:/github/workspace ghcr.io/home-assistant/hassfest:latest` (it reports 0 invalid on success; the brand icon/logo size WARNINGs are pre-existing and non-fatal).
- Manual end-to-end test: run HA in Docker with the component bind-mounted:
  `docker run -d --name ha-ratio-test -p 8123:8123 -v ha_ratio_config:/config -v <repo>/custom_components:/config/custom_components ghcr.io/home-assistant/home-assistant:stable`
  Complete onboarding once in the browser (http://localhost:8123), then extract the access token from `localStorage.hassTokens` — the REST onboarding/login endpoints don't work standalone because the OAuth client is only registered by the frontend. Set up the integration via `POST /api/config/config_entries/flow` (handler `ratio_ev_charger`, then a POST with `username`/`password`), and inspect entities via `GET /api/states`.
- API investigation scripts (`dump_ratio_api.py`, `probe_endpoints.py`, `dump_session_history.py`) live **outside** the repo in `../ratio_debug_tools/` (they take `RATIO_EMAIL`/`RATIO_PASSWORD` env vars). Never commit raw API dumps — they contain personal data; `tools/api_dump/` is git-ignored for that reason.

## Architecture

- **Auth** (`auth.py`): `CognitoAuthManager` performs SRP login (boto3 + `warrant`), confirms/remembers a Cognito device, and refreshes tokens via `GetTokensFromRefreshToken`. Tokens are persisted back into the config entry's `data` (`_persist_tokens`), so re-auth survives restarts. Cognito client/pool IDs are public constants in `const.py`.
- **API** (`api.py`): thin wrapper; every request is a plain `Authorization: Bearer <access token>` call against `https://8q4y72fwo3.execute-api.eu-west-1.amazonaws.com/prod`. `_handle_response` returns `None` for an empty 200 body — guard against that when reading merged data.
- **Coordinator** (`coordinator.py`): one `DataUpdateCoordinator` per config entry (60 s poll) that merges `status` + `settings` (+ cached `history`) into `coordinator.data`. All platform modules read from this dict.
- **Platforms**: `sensor.py`, `binary_sensor.py`, `switch.py`, `select.py`, `number.py`. Entities are keyed by `unique_id = f"{charger_id}_<feature>"`; changing those breaks existing users' registries/dashboards — never rename existing entities.
- **helpers.py**: state constants and indicator-extraction shared across platforms. Platform modules must not import from each other (HA loads them independently) — put shared logic here.
- **Multi-charger**: each charger is a separate config entry; `charger_id` in entry data is the charger's **serialNumber** (e.g. `P00000000026009`), and `user_id` is the Cognito `sub` UUID.

## Ratio API contract (hard-won knowledge, verified live)

- Endpoints: `GET /users/{sub}/chargers/status?id=overview` (list), `GET /users/{sub}/chargers/{serial}/status?id=overview`, `GET/PUT /users/{sub}/chargers/{serial}/settings?id=user|solar|chargeSchedule`, `GET /users/{sub}/session-history?beginTime=<epoch-seconds>&serialNumber=<serial>&nextToken=`, `GET /users/{sub}/vehicles`, `PUT /users/{sub}/chargers/{serial}/command?id=start-charge|stop-charge`.
- Settings payloads use descriptors `{value, isChangeAllowed, allowedValues|lowerLimit/upperLimit}`; PUT bodies are `{transactionId, userSettings: {<key>: <plain value>}}`. `maximumChargingCurrent`/`minimumChargingCurrent` are 6–16 A.
- **PUT → GET propagation takes 5–17 s**; `async_refresh_after_command` waits ~15 s before the confirming refresh. Don't lower this back.
- `chargingState` values: `Standby`, `Charging`, `ChargingWithVentilation`, `PausedByEVSE`, `VehicleDetected`, `Error`. The normalized sensor states (`error/unauthorized/paused/waiting_for_vehicle/charging/idle`) and switch `is_on` semantics are load-bearing for user automations.
- `totalChargingEnergy` (session history) is in **Wh**; session `begin/end.time` are **epoch-seconds strings**.
- Not available in the cloud API: cumulative/MID-meter kWh, live session energy, and per-phase L1/L2/L3 currents/voltages (those exist only over BLE, which this integration deliberately does not use).

## Conventions

- **Release flow**: bump `manifest.json` `version`, merge to `main`, tag `vX.Y.Z`, and publish a GitHub Release (HACS installs/upgrades from the latest release). Tags have occasionally been cut without a manifest bump (v1.2.8/v1.2.9 shipped with manifest 1.2.7) — keep tag and manifest in sync.
- If CI shows no runs after a push, Actions may be disabled in repo settings; re-enable and trigger via `workflow_dispatch` where available (hassfest only runs on push/PR/schedule).
- Keep changes additive for existing users: same unique_ids, names, and state strings unless fixing a bug, and call out state-mapping changes in release notes/PR body.
- `hassfest` is picky about manifest fields and platform structure; a PR that fails hassfest will not merge.
