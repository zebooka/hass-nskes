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

1. Open **Settings → Marketplace** (for Home Assistant 2026.11+) or **HACS** and search for **Новосибирскэнергосбыт** (or use the button above).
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
- Retrieves the account number, address, and supplier details (name and address).
- Fires an event when a meter verification date is approaching.

Data is updated once per hour. The integration creates a separate device with meter and supplier sensors for each account.

### Meter verification event

The `nskes_meter_verification_alert` event is fired when the verification date of an enabled, active meter sensor is 30 calendar days away or less, including when the date has already passed. Under normal operation, the event is fired once per meter and verification date, even after Home Assistant restarts. A new event can be fired if the verification date changes. The integration also creates a persistent Home Assistant notification in the system language.

Event data: `entry_id`, `entity_id`, `account_id`, `contract_id`, `serial_number`, `phase`, `date_state_verification`, and `days_left`. For a past date, `days_left` is negative. The Home Assistant event bus does not persist events: an automation may miss an event if it has not yet loaded at startup. The sent marker is saved after the event is fired and the notification is created. If the marker is not saved, the event may be fired again. Firing an event does not guarantee that an automation has processed it.

Automation example:

```yaml
automation:
  - alias: Meter verification
    triggers:
      - trigger: event
        event_type: nskes_meter_verification_alert
    actions:
      - action: notify.mobile_app_PHONE
        data:
          title: Meter verification is approaching
          message: >-
            Meter #{{ trigger.event.data.serial_number }},
            Acct.No.: #{{ trigger.event.data.account_id }}:
            verification on {{ trigger.event.data.date_state_verification | as_timestamp |
            timestamp_custom('%d.%m.%Y') }}
          data:
            push:
              interruption-level: time-sensitive
```

### Meter reading submission event

The `nskes_send_meters` event accepts a string `account_id` (or `contract_id`) and a list of `readings` for that account. Each list item must contain `serial_number` and `value`. The serial number must exactly match the meter number in the integration. For example, an automation action:

```yaml
- event: nskes_send_meters
  event_data:
    account_id: "123456"
    readings:
      - serial_number: "123-45"
        value: 42.5
```

Before submission, the integration retrieves the current list of active meters from the website for the selected account and checks whether readings can be submitted. Rejected readings and errors are recorded in the log. One event applies to one account; if an account appears in multiple integration entries, the first entry is used.

After processing, the integration requests a full coordinator refresh, including all accounts, their meters, and tariffs. Home Assistant may delay frequent refresh requests. A refresh error does not mean that the submission failed.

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
