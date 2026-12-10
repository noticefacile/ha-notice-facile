# Notice Facile for Home Assistant

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/docs/faq/custom_repositories)
[![Validate](https://github.com/noticefacile/ha-notice-facile/actions/workflows/validate.yml/badge.svg)](https://github.com/noticefacile/ha-notice-facile/actions/workflows/validate.yml)
[![Tests](https://github.com/noticefacile/ha-notice-facile/actions/workflows/tests.yml/badge.svg)](https://github.com/noticefacile/ha-notice-facile/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

*[Version française](README.fr.md)*

Where is the manual of the dishwasher again? This integration looks at the devices
Home Assistant already knows (their **manufacturer** and **model**), finds the matching
user manual and makes it one click away from the device page.

Manuals come from [Notice Facile](https://www.notice-facile.com), a free library of
user manuals in many languages, through its public API.

<p align="center">
  <img src="docs/images/device-page.svg" alt="Device page with the Manual sensor (mockup)" width="640">
</p>

## Features

- A **"... manual" device** connected to each device that has a known manual: it is
  listed under *Connected devices* on the device page, and its **Visit** button opens the
  manual. All of them are also listed on the Notice Facile integration page.
- One **Manual** sensor per device that has a known manual, attached to the device
  itself (Diagnostic section of the device page). The state is the manual title, the
  `url` attribute is the link to the manual page.
- A ready-made **dashboard card** listing every manual with a link.
- Manual pages in **your language** (English, French, German, Spanish, Italian, Dutch,
  Polish, Portuguese). When a manual only exists in another language, the page is still
  shown in your language.
- **Strict matching**: a manual is only attached when both the brand and the model match.
  No manual is better than the manual of another product.
- New devices are looked up as soon as they are added.
- A `notice_facile.lookup` action to find the manual of any device, or of any brand and
  model, from scripts and automations.
- Light on the API: requests are spaced, identical models are looked up once, and results
  are cached for 30 days.
- UI in English, French, German, Spanish, Italian, Dutch and Polish.

## Installation

### HACS (recommended)

1. Open HACS in Home Assistant.
2. Search for **Notice Facile** and download it.
   While the integration is not yet in the HACS default list, add it first as a custom
   repository: HACS menu (three dots) > *Custom repositories* >
   `https://github.com/noticefacile/ha-notice-facile`, type *Integration*.
3. Restart Home Assistant.

### Manual

Copy `custom_components/notice_facile` into the `custom_components` folder of your
Home Assistant configuration, then restart Home Assistant.

## Configuration

1. Go to **Settings > Devices & services > Add integration** and pick **Notice Facile**.
2. Choose the language of the manuals (it defaults to the language of Home Assistant).

That's all. Lookups start once Home Assistant has finished starting. With 100 devices,
the first pass takes a few minutes (one request every 2 seconds at most); after that,
results come from the cache.

The language can be changed later with **Configure** on the integration card. The
manual devices can be turned off there as well (the sensors stay), and the
[Home Keeper links](#home-keeper-optional) turned on.

## Usage

### Open a manual in one click

Each device with a known manual gets a connected device named after it, for example
*Dishwasher manual*:

1. Open the device page (*Settings > Devices & services > Devices*, or from an entity).
2. Under **Connected devices**, click *Dishwasher manual*.
3. Click **Visit**: the manual opens in a new tab.

The page of *Notice Facile* in *Settings > Devices & services* lists all the manual
devices, each with its **Visit** button. These devices have no entities and the original
devices are not modified. A manual device takes the area of its device when it is
created.

### The Manual sensor

Each device with a known manual also gets a sensor such as `sensor.dishwasher_manual`.
In its dialog, the link under *Attributes* is clickable.

| | |
|---|---|
| State | Title of the manual, e.g. `BOSCH SMV4HCX48E` |
| `url` | Link to the manual page |
| `brand`, `model`, `category` | As listed on the manual |
| `document_languages` | Languages of the manual document itself |
| `match` | `exact`, or `close` when the manual covers a slightly different reference (e.g. `FTXM35R` vs `FTXM35R2V1B`) |
| `manual_id`, `language` | Manual identifier and language of the page |

<p align="center">
  <img src="docs/images/more-info.svg" alt="More-info dialog of the Manual sensor (mockup)" width="420">
</p>

The sensors are in the *Diagnostic* category, so they stay out of auto-generated
dashboards.

### A dashboard card with every manual

Add a **Markdown** card (edit the dashboard, *Add card*, *Markdown*, then *Show code
editor*) and paste:

```yaml
type: markdown
title: Manuals
content: |
  {%- set ns = namespace(rows=[]) %}
  {%- for e in integration_entities('notice_facile') if state_attr(e, 'url') %}
  {%- set name = device_attr(e, 'name_by_user') or device_attr(e, 'name') or states(e) %}
  {%- set ns.rows = ns.rows + [{'name': name, 'url': state_attr(e, 'url'), 'title': states(e)}] %}
  {%- endfor %}
  {%- for r in ns.rows | sort(attribute='name') %}
  - [{{ r.name }}]({{ r.url }}) {{ r.title }}
  {%- endfor %}
```

Every device with a manual is listed by name, sorted, with a link to its manual.

<p align="center">
  <img src="docs/images/manuals-card.svg" alt="Markdown card listing all manuals (mockup)" width="380">
</p>

### Home Keeper (optional)

If you use [Home Keeper](https://github.com/prestomation/ha-home-keeper), Notice Facile
can add the manual to your appliances there. Turn on **Add the manual link in Home
Keeper** with **Configure** on the integration card. The option is off by default and is
only shown when Home Keeper is loaded.

- Each Home Keeper appliance whose device has a manual gets one link document, *User
  manual (Notice Facile)* (named in the language of Home Assistant). Virtual appliances
  work too, through the device that Home Keeper creates for them.
- The link is added once. It is updated if the manual page changes, and removed if the
  device has no manual any more. Your own documents are never changed or removed.
- If you delete the link in Home Keeper, it is not added back. If you rename it, the new
  name is kept.
- Appliances that are archived, or whose documents are managed by another integration,
  are left alone. An appliance that already links to the same page is left alone too.
- Turning the option off, or removing Notice Facile, removes our links, and only them.
- This uses the public Home Keeper actions (`list_assets`, `add_asset_document`,
  `update_asset_document`, `remove_asset_document`). Nothing is needed on the Home Keeper
  side and Home Keeper is not a requirement. Nothing is sent to notice-facile.com for it.

How our links are recognised: they all have the document id `notice_facile_manual`.
A document with another id is never touched.

### The `notice_facile.lookup` action

Find a manual from a device or from a brand and model. The action returns data, so call
it with *response variable* (or from *Developer tools > Actions*).

```yaml
action: notice_facile.lookup
data:
  brand: Bosch
  model: SMV4HCX48E
  language: de      # optional, defaults to the configured language
response_variable: manual
```

```yaml
action: notice_facile.lookup
data:
  device_id: 0123456789abcdef0123456789abcdef
response_variable: manual
```

Response:

```yaml
brand: Bosch
model: SMV4HCX48E
language: de
found: true
cached: false
manual:
  id: 321212
  title: BOSCH SMV4HCX48E
  url: https://www.notice-facile.com/de/handbuch/321212/bosch+smv4hcx48e
  category: dishwasher
  languages: [cs, en, fr, lv, nl, ro, sv]
  match: exact
```

Example: send the manual link when the dishwasher reports an error.

```yaml
actions:
  - action: notice_facile.lookup
    data:
      device_id: "{{ device_id('sensor.dishwasher_operation_state') }}"
    response_variable: lookup
  - action: notify.mobile_app_phone
    data:
      message: "Dishwasher error. Manual: {{ lookup.manual.url if lookup.found else 'not found' }}"
```

## Privacy

- Only the **brand and model** of your devices are sent to the Notice Facile API
  (`https://www.notice-facile.com/api/v1/`), plus the language you chose.
- Device names, areas, entity states, IP addresses of your devices, serial numbers or any
  other data never leave Home Assistant.
- No account, no API key, no tracking. Requests carry a `User-Agent` naming this
  integration and its version.
- Results are stored locally in `.storage/notice_facile.cache`.

## How it works

1. For every device of the device registry, the manufacturer is normalised
   (`Signify Netherlands B.V.` becomes `Philips`, `Sonos, Inc.` becomes `Sonos`, legal
   suffixes are removed) and the brand is removed from the model.
2. One search request per device model (`search.php?q=<brand model>&lang=<language>`).
   If the model is unknown, the model ID reported by the integration is tried as well.
3. Results are accepted only if the brand matches and the model is identical, or is a
   longer or shorter version of the same reference (`FTXM35R` / `FTXM35R2V1B`). Accessories
   such as a wall mount *for* a Sonos Era 100 are ignored.
4. If nothing matches in your language, the search is repeated in English, and the
   manual page is then given in your language.
5. Results are cached: 30 days when a manual was found, 7 days when none was found,
   6 hours after a network error. Devices sharing a model share one lookup.

Requests are spaced by at least 2 seconds (the public API allows 120 requests per minute
per IP). If the API answers *429 Too Many Requests*, lookups pause for the requested time.

## Limitations

- Devices without manufacturer or model (many template, virtual or DIY devices) are
  skipped, as well as services and software (Home Assistant, ESPHome, Tasmota...).
- Some integrations report a marketing name or an internal code instead of the commercial
  reference (for instance `Hue color lamp`, `roborock.vacuum.a15`). The integration tries
  both the model and the model ID, but such devices are not always found.
- On a sample of 54 typical devices (lights, plugs, appliances, speakers, printers, network
  gear, heat pumps...), a manual was found for 78 % of them in English, 81 % in German and
  85 % in French, with 1.1 to 2.5 requests per device on the first pass (the English
  fallback costs extra requests in other languages).
- The manual text itself is not downloaded: the integration links to the manual page.

## Removal

Delete the integration from **Settings > Devices & services**. The Manual sensors, the
manual devices and our links in Home Keeper are removed; your devices themselves are not
affected. With HACS, then remove the repository.

## Development

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements_test.txt
ruff check . && ruff format --check .
pytest
```

Tests use recorded answers of the real API (`tests/fixtures`) and never call the network.

## Credits and license

Manuals and manual pages: [notice-facile.com](https://www.notice-facile.com).
Manuals remain the property of their manufacturers.

Code released under the [MIT License](LICENSE).
