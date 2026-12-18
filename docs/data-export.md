# Polestar Data Portal exports

An export requested from the [Polestar Data Portal](https://data-portal.polestar.com/) (GDPR / EU Data Act export) produces four data files for a vehicle: `vts.json`, `chronos.json`, `request_rvdc_<uuid>.xml`, and `request_dro_<uuid>.xml`.

## Export contents

| File | Service | Contents | History? |
|---|---|---|---|
| `vts.json` | Vehicle Telemetry Service | Top-level `telematics` object with the same 8 domains polled by `polestar-telemetry` (`availability`, `battery`, `exterior`, `health`, `odometer`, `parkingClimatization`, `location`, `preCleaning`) and the same JSON schema | **No** — 1 snapshot per domain (latest state only) |
| `chronos.json` | Charging & timers | 7 domains (`chargeLocations`, `overrideChargeTimer`, `globalChargeTimer`, `targetSoc`, `ampLimit`, `isAtChargeLocation`, `parkingClimateTimer`); `isAtChargeLocation` can be `[null]` and `overrideChargeTimer` is not currently polled by `polestar-telemetry` | **No** — 1 entry per domain (latest settings only) |
| `request_rvdc_<uuid>.xml` | Remote Vehicle Data Collection | Periodic UDS diagnostic snapshots across ECUs for the date range requested in the portal | **Yes** — daily/periodic ECU records, date-tagged |
| `request_dro_<uuid>.xml` | Diagnostic Readout (DRO) | Workshop / on-demand diagnostic readouts in the same `<Records>` XML wrapper (empty `<Records></Records>` when none occurred in the requested range) | Event-based (untested with populated records) |

## Why exports cannot backfill `telemetry.db`

- **Latest state only in `vts.json` and `chronos.json`:** the underlying `vts` and `chronos` services only retain the current state per domain, so the export contains the exact same single-snapshot view already returned by the live API.
- **Date-only granularity in `request_rvdc`:** records carry date-only `<Date>` tags (`YYYY-MM-DD`) with no per-snapshot time-of-day on most DIDs (the date range itself is chosen when requesting the export on the Polestar Data Portal).
- **No trips or charging curves:** `request_rvdc` contains no GPS coordinates, `usageMode` transitions, or charging power/rate streams.

What `request_rvdc_<uuid>.xml` *does* expose is diagnostic state that the Polestar Data Portal API omits — most notably the BMS **high-voltage battery State of Health (SoH)**, **per-cell voltages**, and odometer snapshots, which a longer export range may still be useful for tracking over time.

## `request_rvdc` file format

```xml
<Records>
  <Record>
    <Date>2026-01-15</Date>
    <RO><![CDATA[62F120...,62496D...,5902FF...]]></RO>
    <Type>RVDC</Type>
  </Record>
</Records>
```

Each `<RO>` payload is a comma-separated list of raw **UDS (ISO 14229)** hex responses from a single ECU:

- **`62 <DID> <payload>`** — positive response to `ReadDataByIdentifier` (`0x22`), where `<DID>` is a 4-hex-digit Data Identifier. Every block starts with `62F120...`, which carries the ECU's software/part number and identifies the source ECU (important because DIDs are ECU-scoped: the same DID can mean completely different things on two ECUs).
- **`59 02|03|04|06 ...`** — positive response to `ReadDTCInformation` (`0x19`), containing stored diagnostic trouble codes (DTCs) and freeze frames.

## Notable RVDC DIDs

| DID | ECU | Decoding | Meaning & notes | Source |
|---|---|---|---|---|
| `496D` | BECM | `uint32 / 100` (`%`) | HV battery State of Health — **not exposed** by the Polestar Data Portal API | [OBDb/Polestar-2](https://github.com/OBDb/Polestar-2) |
| `4803` | BECM | `uint16` (`V`) | HV battery pack voltage | [OBDb/Polestar-2](https://github.com/OBDb/Polestar-2) |
| `4806` | BECM | `N × uint16`, `raw / 10000` (`V`) | Per-cell HV voltages in 0.1 mV steps (108 cells on the 78/82 kWh pack; sum matches `4803`) | Observed |
| `480E` | BECM | `1` status byte + `N × uint16`, `raw / 100` (`%`) | Per-cell HV SoH (minimum cell matches `496D`) | Observed |
| `DB92` | BECM | ASCII string | HV battery pack serial number | Observed |
| `DD01` / `61BB` | BECM, CEM, etc. / DIM | `uint24` (`km`) | Odometer | [OBDb/Polestar-2](https://github.com/OBDb/Polestar-2) |
| `D906` | DIM | `uint24` (`km`) | Odometer at last service | [OBDb/Polestar-2](https://github.com/OBDb/Polestar-2) |
| `D903` | DIM | `3 × uint16` (`km`, days, hours) | Distance, days, and motor hours since last service | [OBDb/Polestar-2](https://github.com/OBDb/Polestar-2) |
| `4028` | CEM / 12 V BMS | `uint16 / 10` (`%`) | 12 V auxiliary battery State of Charge | [OBDb/Polestar-2](https://github.com/OBDb/Polestar-2) |
| `4025` | CEM / 12 V BMS | `uint16 - 511` (`mA`) | 12 V average static standby current | [OBDb/Polestar-2](https://github.com/OBDb/Polestar-2) |
| `D903` | IHU | Hex-encoded UTF-8 JSON (null-padded) | Recent drive-cycle UTC timestamps (`startDriveCycle` / `stopDriveCycle`) and cellular/Wi-Fi connectivity events (differs from DIM `D903`) | Observed |
| `4659`, `469B` | TCAM | Hex-encoded UTF-8 JSON (null-padded) | Cellular registration reject codes and APN ping diagnostics | Observed |

> [!NOTE]
> All multi-byte integers are big-endian. "Observed" entries were inferred from raw UDS responses and verified against pack/cell invariants (`sum(4806) ≈ 4803`, `min(480E) ≈ 496D`), but are not documented in OBDb.

## Privacy

Like `telemetry.db`, all export files (`vts.json`, `chronos.json`, `request_rvdc_*.xml`, `request_dro_*.xml`) contain vehicle-identifying data such as the VIN, GPS position, HV battery serial number, and timestamps. Keep export files out of git — place them in the gitignored `export/` directory if inspecting locally.

## Attribution

Signal definitions for `496D`, `4803`, `DD01`, `61BB`, `D903` (DIM), `D906`, `4028`, and `4025` are from [OBDb/Polestar-2](https://github.com/OBDb/Polestar-2) ([CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/), see [OBDb](https://github.com/OBDb)).
