# Scope & Ontology — v1 `ResidentialSplitSystem`

> **[CUSTOM-OPERATIONAL-TERM]**: `ResidentialSplitSystem`, the 5 `facet_tag` identifiers (`ANATOMY`, `PHYSICS_BEHAVIOR`, `SPECS_TOLERANCE`, `FAILURE_MODES`, `DIAGNOSTIC_TEST`), and `[UNMAPPED-ENTITY]` are software-modeling terms introduced where standard ASHRAE/ACCA/NEC/OEM nomenclature does not define a strict schema hierarchy or graph partition for deterministic extraction and multi-module consumption.

## 1. v1 Canonical Component Hierarchy (`ResidentialSplitSystem`)

All extracted facts, diagnostic steps, and physical relations MUST normalize component identifiers exclusively to the canonical PascalCase names below.

### Subsystem 1: `CondenserUnit`
- `Contactor`
- `DualRunCapacitor`
- `Compressor`
- `CondenserFanMotor`
- `CondenserCoil`
- `HighPressureSwitch`
- `LowPressureSwitch`

### Subsystem 2: `Furnace`
- `ControlTransformer`
- `LowVoltageFuse`
- `IntegratedControlBoard`
- `InducerMotor`
- `PressureSwitch`
- `HotSurfaceIgniter`
- `GasValve`
- `FlameSensor`
- `LimitSwitch`
- `BlowerMotor`
- `EvaporatorCoil`
- `MeteringDevice`

### Subsystem 3: `Thermostat`
- `ThermostatSubbase`
- `ControlLogic`

## 2. Unmapped Entity Policy (`[UNMAPPED-ENTITY]`)

- Any physical part, sub-assembly, accessory, or control element referenced in a video transcript or OEM PDF that is **outside** the 21 canonical components above MUST NOT be silently renamed, guessed, or forced into an unrelated component.
- Flag every out-of-catalog entity explicitly with `[UNMAPPED-ENTITY]` (for example, `CrankcaseHeater [UNMAPPED-ENTITY]` or `CondensateFloatSwitch [UNMAPPED-ENTITY]`) so reviewers can decide whether to extend the ontology in a future version before promoting staging records into `canonical_core.db`.

## 3. Five Mandatory Component Facets

Every encyclopedic, specification, physical, or failure fact stored in `component_facets` MUST use exactly one of the five canonical `facet_tag` values below and retain exact verbatim source traceability (`<video_id> [HH:MM:SS]` or `<pdf_id> (p. X)`):

| `facet_tag` | Scope of Extracted Knowledge | Primary Consumers |
| --- | --- | --- |
| `ANATOMY` | Physical construction, terminals, sub-parts, mounting location, and electrical/refrigerant interfaces. | Learning |
| `PHYSICS_BEHAVIOR` | Normal operating sequence, electrical/thermodynamic principles, and state transitions. | Simulation, Learning |
| `SPECS_TOLERANCE` | Verbatim source-stated ratings, electrical values, resistances, voltages, pressures, or temperatures (never invented). | Simulation, FieldOps Troubleshooting |
| `FAILURE_MODES` | Known wear, electrical, mechanical, or airflow/refrigerant failure mechanisms and resulting symptoms. | FieldOps Troubleshooting, Simulation |
| `DIAGNOSTIC_TEST` | Component-level field inspection, isolation, or measurement criteria grounded in source material. | FieldOps Troubleshooting |

## 4. Separation of Concerns

- **`component_facets`** stores atomic, component-scoped encyclopedic, physical, specification, failure, and test facts reusable across Learning, Simulation, and FieldOps modules.
- **`troubleshooting_tree`** stores ordered, symptom-driven diagnostic decision steps (`step`, `rule_type`, `test_procedure`, `expected_threshold`, `failure_action`) for resolving a specific `primary_symptom`.
- Do not duplicate narrative prose across both structures: place reusable component facts in `component_facets` and sequential fault-isolation steps in `troubleshooting_tree`.
