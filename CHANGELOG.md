# Changelog

## 1.7.1 - 2026-12-18

### Fixed

- Duplicating an entity opens a draft. Saving creates one entity with its final
  name and register settings. Canceling discards the draft.
- Failed entity saves keep the form open with the entered settings so the save
  can be retried.

### Documentation

- Explained how to reuse existing entity IDs, migrate write automations from
  Home Assistant's YAML Modbus integration, and remove orphaned copies left by
  earlier versions.

## 1.7.0 - 2026-12-17

### Added

- Read text from holding registers (`0x03`) using the `string` sensor data type
  in the profile editor and integration options.
- Reorder entities in a profile and turn off Modbus read batching to poll in
  the saved order (#21).
- Group several Modbus read codes under one select option and specify which
  code to write when it is selected (#22).

## 1.6.0 - 2026-12-12

### Added

- Enable or disable a hub directly from the sidebar. A disabled hub keeps
  its settings and entities in the profile and stops Modbus polling and writes.
- Read text from 1–125 consecutive input registers (`0x04`) with the new
  `string` sensor data type. Text is decoded as UTF-8, including ASCII, using
  the configured byte and word order.
- Select entities expose the decoded Modbus code as a `raw_value` state
  attribute, including when the code has no matching option.

### Changed

- Enum sensor and select mappings display labels in numeric Modbus code order
  in Home Assistant and in the sidebar editor.
- The sidebar applies the configured decimal places to number controls and
  keeps the full value available when editing. Home Assistant controls the
  formatting of its own number controls.

### Fixed

- Enum sensors display an unmapped Modbus code as text instead of rejecting
  the state.
- Hub shutdown waits for active pulses to send their off command before
  closing the connection, including when a hub is disabled.

## 1.5.1 - 2026-12-04

### Added

- The editor remembers the sort column and direction for each hub in the
  browser. **Profile order** restores the order defined in the device profile.
  [#6](https://github.com/Idelmaeaen/HA-Universal-Modbus/issues/6)
- **Show data type** adds an optional sortable column. Register addresses now
  show **R** for read-only access or **R/W** for read and write access.
  [#6](https://github.com/Idelmaeaen/HA-Universal-Modbus/issues/6)

## 1.5.0 - 2026-12-04

### Added

- Hubs can enforce a minimum pause in milliseconds between Modbus requests,
  including polling and write feedback. The default is `0`. Enter `2100` for
  a 2.1-second pause. While a pause is active, the client makes one attempt per
  request and polling still retries failed batches as individual reads.
  [#11](https://github.com/Idelmaeaen/HA-Universal-Modbus/issues/11)

### Documentation

- The README now includes a copyable JSON mapping for select entities and shows
  how labels correspond to register values.
  [#12](https://github.com/Idelmaeaen/HA-Universal-Modbus/issues/12)

## 1.4.0 - 2026-11-21

### Added

- Entities can use different Modbus Unit IDs over one hub's TCP connection.
  Leaving an entity's Unit ID blank uses the hub default. [#7](https://github.com/Idelmaeaen/HA-Universal-Modbus/issues/7)
- Entities can override the hub's scan interval. Entities with the same interval
  are polled together, with contiguous reads batched by unit and register area. [#8](https://github.com/Idelmaeaen/HA-Universal-Modbus/issues/8)

### Changed

- Writable entities can read their feedback register immediately after a Modbus
  write acknowledgement or after the last command of a pulse. This confirmation
  is enabled by default when a feedback register is configured. Ordinary writes
  update the entity on acknowledgement without triggering a full hub scan. [#8](https://github.com/Idelmaeaen/HA-Universal-Modbus/issues/8)

### Fixed

- The **Add entity** button is available above the table. Long register names
  wrap, and live errors update without resetting the table's scroll position. [#6](https://github.com/Idelmaeaen/HA-Universal-Modbus/issues/6)
- Renaming a register updates the integration-provided entity name in Home
  Assistant and preserves the existing entity ID and any custom name. [#6](https://github.com/Idelmaeaen/HA-Universal-Modbus/issues/6)
- Hub creation, editing, and import now accept Unit ID 255. [#9](https://github.com/Idelmaeaen/HA-Universal-Modbus/issues/9)

## 1.3.2 - 2026-10-24

### Fixed

- The once-per-second sidebar refresh now updates live values and diagnostics
  in place instead of rebuilding the complete entity table, preventing the
  page from moving while it is scrolled.

## 1.3.1 - 2026-10-24

### Fixed

- The sidebar now preserves the vertical scroll position of the entity list
  while live Modbus values are refreshed.

## 1.3.0 - 2026-10-20

### Changed

- Register-area selectors and the entity table now display the corresponding
  Modbus read function codes and protocol names (`0x01` through `0x04`).
- The sidebar editor now remembers the selected hub across page reloads and
  later visits in the same browser.
- The entity table can now be scrolled horizontally on narrow mobile screens,
  keeping all values and controls accessible.
- Updated the entity-settings documentation and screenshot to show the new
  Modbus read-function labels.

### Fixed

- The mobile entity table now preserves its horizontal scroll position during
  live Modbus polling updates.

## 1.2.0 - 2026-10-19

### Added

- Added a per-entity Modbus write-mode selector with protocol function names:
  `0x05 Write Single Coil`, `0x0F Write Multiple Coils`,
  `0x06 Write Single Register`, and `0x10 Write Multiple Registers`.
- Added an `Auto` mode that preserves the previous write behavior for existing
  profiles.
- Documented how write modes map to Modbus function codes.

### Fixed

- Writable entities can now control devices that require function `0x0F` or
  `0x10` even when only one coil or holding register is written.

Earlier release notes are available on the
[GitHub releases page](https://github.com/Idelmaeaen/HA-Universal-Modbus/releases).
