"""API client for NSKES integration."""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any
from urllib.parse import quote, urlencode, urljoin, urlsplit

import aiohttp

from .const import (
    API_BASE_URL,
    API_URL_LOGIN,
    API_URL_DEBTS_ACCOUNTS,
    API_URL_METER_READINGS,
    FORM_CSRF_TOKEN_FIELD,
    FORM_TYPE_LOGIN_FIELD,
    FORM_TYPE_LOGIN_EMAIL,
    FORM_TYPE_LOGIN_PHONE,
    FORM_LOGIN_FIELD,
    FORM_PWD_FIELD,
)
from .html_parser import (
    html_to_str,
)

_LOGGER = logging.getLogger(__name__)

class DebugWriter:
    def __init__(self) -> None:
        self.data = bytearray()

    async def write(self, chunk: bytes) -> None:
        self.data.extend(chunk)


class NSKESAPIConnectionError(Exception):
    """The NSKES service could not be reached or returned an error."""


class NSKESAPIAuthError(NSKESAPIConnectionError):
    """The NSKES session is not authenticated."""


class NSKESAPIClient:
    """Client for interacting with NSKES API."""

    def __init__(self, username: str, password: str) -> None:
        """Initialize the API client with an isolated HTTP session."""
        self.username = username
        self.password = password
        self.session: aiohttp.ClientSession | None = None
        self.csrf_token: str | None = None

    async def __aenter__(self) -> NSKESAPIClient:
        """Create an HTTP session and cookie jar isolated to this client."""
        self.session = aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar())
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        """Close the HTTP session and discard its account-specific cookies."""
        if self.session is not None:
            await self.session.close()
            self.session = None

    @property
    def _session(self) -> aiohttp.ClientSession:
        """Return the active session, requiring use as an async context manager."""
        if self.session is None:
            raise RuntimeError("NSKESAPIClient must be used as an async context manager")
        return self.session

    async def preflight(self) -> dict[str, str] | None:
        """Initialize the session and obtain the CSRF token from the login page."""
        url = urljoin(API_BASE_URL, API_URL_LOGIN)

        try:
            async with self._session.get(url) as response:
                if response.status != 200:
                    _LOGGER.error("Preflight request to url %s failed with status %d", url, response.status)
                    return None

                html = await response.text()
                csrf_token = html_to_str(html, "head meta[name=csrf-token]", attribute="content")
                if not csrf_token:
                    _LOGGER.error("CSRF token not found in HTML response")
                    return None

                self.csrf_token = csrf_token
                _LOGGER.debug("Preflight successful, session initialized")

                return {
                    FORM_CSRF_TOKEN_FIELD: csrf_token,
                }

        except aiohttp.ClientError as e:
            _LOGGER.error("Error during preflight request: %s", e)
            return None
        except Exception as e:
            _LOGGER.exception("Unexpected error during preflight: %s", e)
            return None


    @staticmethod
    def _is_login_page(html: str) -> bool:
        return 'class="auth-form"' in html or 'action="/login/"' in html

    @staticmethod
    def _log_page_diagnostics(page_name: str, response: aiohttp.ClientResponse, html_content: str) -> None:
        _LOGGER.debug("%s response: status=%d, url=%s", page_name, response.status, response.url)

    def _assert_authenticated(self, response: aiohttp.ClientResponse) -> None:
        if response.status in (401, 403) or response.url.path.rstrip("/") == "/login":
            raise NSKESAPIAuthError("NSKES session is not authenticated")

    async def _assert_is_ok(self, response: aiohttp.ClientResponse, page_name: str, method: str = 'GET', status: int = 200) -> None:
        if response.status != status:
            text = await response.text()
            _LOGGER.error("Failed to fetch %s: %s", page_name, text)
            raise NSKESAPIConnectionError(f"{page_name.capitalize()} {method} request failed with HTTP status {response.status}")

    async def login(self) -> bool:
        if not self.csrf_token:
            raise NSKESAPIConnectionError("Preflight must be called before login")

        url = urljoin(API_BASE_URL, API_URL_LOGIN)
        form_payload = urlencode(
            {
                FORM_CSRF_TOKEN_FIELD: self.csrf_token,
                FORM_TYPE_LOGIN_FIELD: FORM_TYPE_LOGIN_EMAIL if "@" in self.username else FORM_TYPE_LOGIN_PHONE,
                FORM_LOGIN_FIELD: self.username,
                FORM_PWD_FIELD: self.password,

            },
            doseq=False,
            encoding="utf-8",
            safe="",
        )
        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "Origin": API_BASE_URL,
            "Referer": urljoin(API_BASE_URL, API_URL_LOGIN),
        }

        _LOGGER.debug("Login: %s", self.username)

        try:
            async with self._session.post(
                    url,
                    data=form_payload,
                    headers=headers,
            ) as response:
                if response.status != 200:
                    raise NSKESAPIConnectionError(
                        f"Login request failed with HTTP status {response.status}"
                    )
                html = await response.text()
                self._log_page_diagnostics("Login", response, html)

                if self._is_login_page(html):
                    _LOGGER.error("Login was not accepted: %s", html_to_str(html, "#loginForm .errorMessage"))
                    return False

                self.csrf_token = html_to_str(html, "head meta[name=csrf-token]", attribute="content")
                if not self.csrf_token:
                    raise NSKESAPIConnectionError("CSRF token not found in login response")

            _LOGGER.debug("Login response accepted and session verified")
            return True

        except NSKESAPIConnectionError:
            raise
        except Exception as err:
            raise NSKESAPIConnectionError("Failed to connect to NSKES during login") from err

    async def get_debts_accounts(self) -> dict[str, Any]:
        url = urljoin(API_BASE_URL, API_URL_DEBTS_ACCOUNTS)
        try:
            async with self._session.get(
                url,
                headers={
                    "X-Requested-With": "XMLHttpRequest",
                    "Accept": "application/json, text/javascript, */*; q=0.01",
                },
            ) as response:
                self._assert_authenticated(response)
                await self._assert_is_ok(response, 'debts accounts')
                data = await response.json()
                if not isinstance(data, dict) or not isinstance(data.get("items"), list):
                    raise NSKESAPIConnectionError("Invalid debts accounts GET response")
                return data
        except NSKESAPIConnectionError:
            raise
        except Exception as err:
            raise NSKESAPIConnectionError("Failed to fetch accounts from NSKES") from err

    async def get_meters_readings(self, contract_id: str) -> list[dict[str, Any]]:
        url = urljoin(API_BASE_URL, API_URL_METER_READINGS)
        try:
            async with self._session.get(
                url,
                params={"contractId": contract_id, "asJson": 1},
                headers={
                    "X-Requested-With": "XMLHttpRequest",
                    "Accept": "application/json, text/javascript, */*; q=0.01",
                },
            ) as response:
                self._assert_authenticated(response)
                await self._assert_is_ok(response, 'meter readings')
                data = await response.json()
                if not isinstance(data, dict) or not isinstance(data.get("devices"), list):
                    raise NSKESAPIConnectionError("Invalid meters readings GET response")
                return data.get("devices")
        except NSKESAPIConnectionError:
            raise
        except Exception as err:
            raise NSKESAPIConnectionError("Failed to fetch meters readings from NSKES") from err

    async def post_meters_readings(self, contract_id: str, payload: dict[str, Any], remember: bool) -> dict[str, Any] | None:
        if not self.csrf_token:
            raise NSKESAPIConnectionError("Preflight must be called before meter submission")

        url = urljoin(API_BASE_URL, API_URL_METER_READINGS)
        form = aiohttp.MultipartWriter("form-data")
        for name, value in payload.items():
            for item in value if isinstance(value, (list, tuple)) else (value,):
                part = form.append(str(item))
                part.headers.pop("Content-Type", None)
                part.set_content_disposition("form-data", name=name)
        part = form.append("1")
        part.headers.pop("Content-Type", None)
        part.set_content_disposition("form-data", name="remember" if remember else "calculate")
        try:
            debug_writer = DebugWriter()
            await form.write(debug_writer)

            _LOGGER.debug(
                "Meter readings request: url=%s, params=%s, content_type=%s, body=%s",
                url,
                {"contractId": contract_id},
                form.headers["Content-Type"],
                debug_writer.data.decode("utf-8", errors="replace"),
            )

            async with self._session.post(
                url,
                params={"contractId": contract_id},
                data=form,
                headers={
                    "X-Requested-With": "XMLHttpRequest",
                    "Accept": "application/json, text/javascript, */*; q=0.01",
                    "X-Csrf-Token": self.csrf_token,
                },
                allow_redirects=True,
            ) as response:
                await self._assert_is_ok(response, "meter readings", method="POST")
                data = await response.json()
                if data.get("Error") is True:
                    raise NSKESAPIConnectionError(data.get("ErrorText"))
        except (aiohttp.ClientError, TimeoutError) as err:
            raise NSKESAPIConnectionError("Failed to connect to NSKES during meter submission") from err

    def _parse_date(self, date_str: str, format_in: str = "%d.%m.%Y") -> str | None:
        """Parse date string and convert to ISO format (YYYY-MM-DD)."""
        try:
            return datetime.strptime(date_str.strip(), format_in).strftime("%Y-%m-%d") if date_str != "" else None
        except (ValueError, AttributeError) as e:
            _LOGGER.warning("Failed to parse date '%s': %s", date_str, e)
            return None
