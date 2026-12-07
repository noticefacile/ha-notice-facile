# Notice Facile for Home Assistant

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/docs/faq/custom_repositories)
[![Validate](https://github.com/notice-facile/ha-notice-facile/actions/workflows/validate.yml/badge.svg)](https://github.com/notice-facile/ha-notice-facile/actions/workflows/validate.yml)
[![Tests](https://github.com/notice-facile/ha-notice-facile/actions/workflows/tests.yml/badge.svg)](https://github.com/notice-facile/ha-notice-facile/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

*[Version française](README.fr.md)*

Where is the manual of the dishwasher again? This integration looks at the devices
Home Assistant already knows (their **manufacturer** and **model**), finds the matching
user manual and adds a **Manual** sensor to each device, with a direct link to it.

Manuals come from [Notice Facile](https://www.notice-facile.com), a free library of
user manuals in many languages, through its public API.

<p align="center">
  <img src="docs/images/device-page.svg" alt="Device page with the Manual sensor (mockup)" width="640">
</p>

## Features

- One **Manual** sensor per device that has a known manual, attached to the device
  itself (Diagnostic section of the device page). The state is the manual title, the
  `url` attribute is the link to the manual page.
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
   `https://github.com/notice-facile/ha-notice-facile`, type *Integration*.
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

The language can be changed later with **Configure** on the integration card.

## Usage

### On the device page

Each device with a known manual gets a sensor such as `sensor.dishwasher_manual`:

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

Add a **Markdown** card with this content:

```jinja
{% for e in integration_entities('notice_facile') | sort %}
{%- set name = device_attr(e, 'name_by_user') or device_attr(e, 'name') %}
- [{{ name }}]({{ state_attr(e, 'url') }}) {{ states(e) }}
{% endfor %}
```

<p align="center">
  <img src="docs/images/manuals-card.svg" alt="Markdown card listing all manuals (mockup)" width="380">
</p>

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
- The manual text itself is not downloaded: the sensor links to the manual page.

## Removal

Delete the integration from **Settings > Devices & services**. The Manual sensors are
removed; the devices themselves are not affected. With HACS, then remove the repository.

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
