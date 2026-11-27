[English](/README.en.md) | [Русский](/README.md)

# Интеграция Новосибирскэнергосбыта для Home Assistant

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5)](https://hacs.xyz)
[![Release](https://img.shields.io/github/v/release/zebooka/hass-nskes?label=release&color=blue)](https://github.com/zebooka/hass-nskes/releases/latest)
![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2024.12%2B-blue?logo=home-assistant)
[![License](https://img.shields.io/github/license/zebooka/hass-nskes?color=green)](https://github.com/zebooka/hass-nskes/blob/master/LICENSE)
![Custom Integration](https://img.shields.io/badge/Custom%20Integration-orange)
[![Спонсировать на Cloudtips](https://img.shields.io/badge/donate-cloudtips-FFDD2D.svg)](https://pay.cloudtips.ru/p/34ce579c)
[![Русский язык](https://img.shields.io/badge/Русский%20язык-ДА-red)](https://ru.wikipedia.org/wiki/%D0%9F%D1%83%D1%88%D0%BA%D0%B8%D0%BD,_%D0%90%D0%BB%D0%B5%D0%BA%D1%81%D0%B0%D0%BD%D0%B4%D1%80_%D0%A1%D0%B5%D1%80%D0%B3%D0%B5%D0%B5%D0%B2%D0%B8%D1%87)

<img src="https://github.com/zebooka/hass-nskes/blob/master/custom_components/nskes/brand/logo@2x.png?raw=true" alt="Новосибирскэнергосбыт" width="512"/>

Интеграция Новосибирскэнергосбыта для Home Assistant для получения информации о счетчиках электроэнергии.

## Установка

### Marketplace или HACS (рекомендуется)

[![Откройте свой экземпляр Home Assistant и перейдите к репозиторию в магазине Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=zebooka&repository=hass-nskes&category=integration)

1. Откройте Настройки → **Marketplace** (для Home Assistant 2026.11+) или **HACS** и выполните поиск **Новосибирскэнергосбыт** (или воспользуйтесь кнопкой выше).
2. Откройте **Новосибирскэнергосбыт**, выберите **Скачать** (Download) и подтвердите действие.
3. Перезапустите Home Assistant, а затем перейдите к разделу [Настройка](#Настройка).

### HACS: пользовательский репозиторий

1. В HACS откройте **⋮ → Пользовательские репозитории**.
2. Добавьте `https://github.com/zebooka/hass-nskes` с типом **Integration**.
3. Найдите **Новосибирскэнергосбыт** и установите интеграцию.
4. Перезапустите Home Assistant.
5. Добавьте интеграцию через **Настройки → Устройства и службы**.

### Ручная установка

1. Скопируйте папку `nskes` в папку `custom_components` в вашем Home Assistant.
2. Перезапустите Home Assistant.
3. Добавьте интеграцию через **Настройки → Устройства и службы**.

## Настройка

Эта интеграция может быть настроена через пользовательский интерфейс Home Assistant:

1. Откройте **Настройки → Устройства и службы**.
2. Нажмите `+ Добавить интеграцию`.
3. Поищите **Новосибирскэнергосбыт**.
4. Заполните параметры учётной записи.

Используются логин и пароль от личного кабинета Новосибирскэнергосбыт. Данные проверяются до создания интеграции. Если пароль изменился, Home Assistant предложит повторно пройти аутентификацию.

## Возможности интеграции

- Получать список активных счетчиков (вкл. серийный номер, тип счетчика, дата следующей поверки, текущее значение, дата предыдущей передачи показаний)

Данные обновляются один раз в час. Интеграция создаёт сущности для показаний счётчиков и тарифов, доступных в личном кабинете на момент настройки.

## Ограничения и устранение неполадок

- Интеграция работает только с личными кабинетами Новосибирскэнергосбыт.
- Если сайт Новосибирскэнергосбыт недоступен, Home Assistant повторит подключение автоматически.
- Новые счётчики автоматически.
- Для удаления откройте страницу интеграции в **Настройки → Устройства и службы** и выберите **Удалить**.

## Поддержка

Отчёты об ошибках и предложения, направляйте через [репозиторий на GitHub](https://github.com/zebooka/hass-nskes).

## Лицензия

Этот проект распространяется под открытой лицензией MIT.

## Спасибо

- GPT-6.1 Terra
