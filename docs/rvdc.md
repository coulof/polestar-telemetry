# RVDC data exports (`request_rvdc`)

RVDC (**Remote Vehicle Data Collection**) is Volvo/Polestar's internal diagnostic collection system. The `request_rvdc_<uuid>.xml` file included in a Polestar Data Portal / GDPR export holds periodic ECU diagnostic snapshots rather than trip or charging telemetry.

## Why it cannot backfill `telemetry.db`

- **Date-only granularity:** records carry date-only `<Date>` tags (`YYYY-MM-DD`) with no per-snapshot time-of-day on most DIDs (the date range itself is chosen when requesting the export on the Polestar Data Portal).
- **No trips or charging curves:** there are no GPS coordinates, `usageMode` transitions, or charging power/rate streams.

What it *does* expose is diagnostic state that the Polestar Data Portal API omits — most notably the BMS **high-voltage battery State of Health (SoH)**, **per-cell voltages**, and odometer snapshots, which a longer export range may still be useful for tracking over time.

## File format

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

## Notable DIDs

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

Like `telemetry.db`, RVDC exports contain vehicle-identifying data (such as the HV battery serial number and connectivity/drive-cycle timestamps). Keep export files out of git — place them in the gitignored `export/` directory if inspecting locally.

## Attribution

Signal definitions for `496D`, `4803`, `DD01`, `61BB`, `D903` (DIM), `D906`, `4028`, and `4025` are from [OBDb/Polestar-2](https://github.com/OBDb/Polestar-2) ([CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/), see [OBDb](https://github.com/OBDb)).
