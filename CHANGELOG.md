# Changelog

## 0.3.0 - 2026-12-10

### Added

- Optional link of each manual in [Home Keeper](https://github.com/prestomation/ha-home-keeper):
  with the new option *Add the manual link in Home Keeper* (off by default, shown only when
  Home Keeper is loaded), each Home Keeper appliance whose device has a manual gets one
  *User manual (Notice Facile)* link document. It uses the public Home Keeper actions only,
  with the fixed document id `notice_facile_manual`: no duplicate across restarts and
  reloads, the URL is updated when the manual changes, the user's documents are never
  touched, a link deleted by the user is not added back. Turning the option off, or
  removing the integration, removes our links only. Home Keeper is an optional
  `after_dependencies`, not a requirement.
- Diagnostics: Home Keeper counters (no ids).

### Fixed

- Reloading the integration, or changing an option, after a restart of Home Assistant no
  longer logs the error "Unable to remove unknown job listener".
- Removing the integration now also deletes its manual cache from `.storage`.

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
