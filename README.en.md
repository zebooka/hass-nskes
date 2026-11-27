[English](/README.en.md) | [Русский](/README.md)

# NSKES Integration for Home Assistant

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5)](https://hacs.xyz)
[![Release](https://img.shields.io/github/v/release/zebooka/hass-nskes?label=release&color=blue)](https://github.com/zebooka/hass-nskes/releases/latest)
![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2024.12%2B-blue?logo=home-assistant)
[![License](https://img.shields.io/github/license/zebooka/hass-nskes?color=green)](https://github.com/zebooka/hass-nskes/blob/master/LICENSE)
![Custom Integration](https://img.shields.io/badge/Custom%20Integration-orange)
[![Sponsor on Cloudtips](https://img.shields.io/badge/donate-cloudtips-FFDD2D.svg)](https://pay.cloudtips.ru/p/34ce579c)
[![Русский язык](https://img.shields.io/badge/Russian%20language-ДА-red)](https://en.wikipedia.org/wiki/Alexander_Pushkin)

<img src="https://github.com/zebooka/hass-nskes/blob/master/custom_components/nskes/brand/logo@2x.png?raw=true" alt="NSKES" width="512"/>

An integration for the NSKES (Novosibirskenergosbyt) housing and utility service in Home Assistant. It provides meter information for electricity provider in Novosibirsk.

## Installation

### Marketplace or HACS (recommended)

[![Open your Home Assistant instance and show the repository in the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=zebooka&repository=hass-nskes&category=integration)

1. Open Settings → **Marketplace** (for Home Assistant 2026.11+) or **HACS** and search for **Новосибирскэнергосбыт** (or use the button above).
2. Open **Новосибирскэнергосбыт**, select **Download**, and confirm the action.
3. Restart Home Assistant, then continue with [Configuration](#configuration).

### HACS: Custom repository

1. In HACS, open **⋮ → Custom repositories**.
2. Add `https://github.com/zebooka/hass-nskes` with type **Integration**.
3. Find **Новосибирскэнергосбыт** and install the integration.
4. Restart Home Assistant.
5. Add the integration in **Settings → Devices & services**.

### Manual installation

1. Copy the `nskes` directory to your Home Assistant `custom_components` directory.
2. Restart Home Assistant.
3. Add the integration in **Settings → Devices & services**.

## Configuration

This integration is configured through the Home Assistant user interface:

1. Open **Settings → Devices & services**.
2. Select `+ Add integration`.
3. Search for **Новосибирскэнергосбыт**.
4. Enter your account credentials.

Use the username and password from your NSKES personal account. Credentials are validated before the integration entry is created. If the password changes, Home Assistant prompts you to reauthenticate.

## Features

- Retrieves active meters, including serial number, meter type, next verification date, current reading, and the date of the most recent reading submission.

Data is updated once per hour. The integration creates entities for the meter readings and tariffs available in the personal account when the integration is set up.

## Limitations and troubleshooting

- The integration works only with NSKES personal accounts in Novosibirsk.
- If the NSKES website is unavailable, Home Assistant retries the connection automatically.
- New meters are added automatically.
- To remove the integration, open its page under **Settings → Devices & services** and select **Delete**.

## Support

Report bugs and suggestions through the [GitHub repository](https://github.com/zebooka/hass-nskes).

## License

This project is distributed under the MIT License.

## Thanks

- GPT-6.1 Terra
