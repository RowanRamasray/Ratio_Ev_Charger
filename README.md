# Ratio EV Charger

[![hacs_badge](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://github.com/hacs/integration)

Home Assistant integration for Ratio EV Chargers.

## Screenshots

### Setup

Enter your Ratio account credentials to get started.

![Setup](images/setup.png)

### Device Created

After successful authentication, your charger is automatically discovered.

![Device Created](images/device_created.png)

### Device Dashboard

Monitor and control your Ratio EV Charger directly from Home Assistant.

![Dashboard](images/dashboard.png)

## Installation

### HACS (Recommended)

1. Open HACS in your Home Assistant instance.
2. Search for "Ratio EV Charger" and install it.
3. Restart Home Assistant.

### Manual

1. Copy the contents of this repository into `custom_components/ratio_ev_charger/` in your Home Assistant configuration directory.
2. Restart Home Assistant.

## Configuration

1. Go to **Settings** > **Devices & Services** > **Add Integration**.
2. Search for "Ratio EV Charger".
3. Enter your credentials and follow the setup flow.

If your Ratio account has multiple chargers, select the charger to add. Repeat
the setup flow with the same account credentials for each additional charger.
Each charger is configured as a separate Home Assistant integration entry.

## Features

- Monitor charger status and sensors
- Start and stop charging sessions
- Select charging modes
- Energy sensors: last session energy and total charged energy (Wh, from the Ratio session history)
- Adjustable minimum/maximum charging current (number entities)
- EVCC-compatible status sensor (`A` = ready, `B` = connected, `C` = charging)

### EVCC

To use this charger with [EVCC](https://evcc.io) via its Home Assistant plugin,
map the entities as follows:

| EVCC parameter | Entity |
|---|---|
| Charging status | `sensor.ratio_ev_charger_charger_status_evcc` (A/B/C) |
| Enabled status | `binary_sensor.ratio_ev_charger_charging_authorized` |
| Enable switch | `switch.ratio_ev_charger_charge_control` |
| Maximum current | `number.ratio_ev_charger_maximum_charging_current` (6-16 A per phase) |
| Power | `sensor.ratio_ev_charger_charging_power` |
| Energy | `sensor.ratio_ev_charger_charged_energy_90_days` (Wh, rolling window) |

Per-phase L1/L2/L3 currents and voltages are not exposed by the Ratio cloud API.

The ids above are for a single-charger setup. With multiple chargers configured,
Home Assistant disambiguates duplicate entity ids with a `_2`, `_3` suffix —
check the actual entity ids on the charger's device page.
