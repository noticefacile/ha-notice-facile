# Changelog

## 0.2.0 - 2026-12-07

### Added

- One-click access to the manuals: a "... manual" device is connected to each device that
  has a manual. It is listed under *Connected devices* on the device page and its **Visit**
  button opens the manual page. All manual devices are also listed on the Notice Facile
  integration page. They have no entities and the original devices are not modified.
  The device name is translated, it follows renames of the device, and the manual device
  takes the area of its device when it is created.
- Option to turn the manual devices off (*Configure* on the integration card).
- README: a ready-to-paste Markdown dashboard card that lists every manual with a link
  (tested against the Home Assistant template engine).

### Fixed

- Compatibility with the device registry of Home Assistant 2026.10 and later (one config
  entry per device): no more deprecation warnings about `device_registry.devices` and
  `DeviceEntry.config_entries`.
- Removing a device no longer logs an error while its Manual sensor is removed. Sensors
  of devices removed while the integration was stopped are cleaned up at startup.

## 0.1.1 - 2026-12-07

- Brand icons bundled in the integration (`brand/` folder, Home Assistant 2026.3+).

## 0.1.0 - 2026-12-07

- First release: Manual sensor per device, `notice_facile.lookup` action, 30-day cache,
  manual pages in 8 languages, UI in 7 languages.
