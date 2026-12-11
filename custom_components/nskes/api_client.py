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
    API_URL_POST_METER_READINGS,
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
        self.accounts: dict[str, str] = {}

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
        """Perform preflight request to get FORM_TOKEN and JSESSIONID."""
        url = urljoin(API_BASE_URL, API_URL_LOGIN)

        try:
            async with self._session.get(url) as response:
                if response.status != 200:
                    _LOGGER.error("Preflight request to url %s failed with status %d", url, response.status)
                    return None

                html = await response.text()
                csrf_token = html_to_str(html, f"form.auth-form input[name={FORM_CSRF_TOKEN_FIELD}]", attribute="value")
                if not csrf_token:
                    _LOGGER.error("CSRF_TOKEN not found in HTML response")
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
        """Return whether an HTML response contains the login form."""
        return (
                'class="auth-form"' in html
                or 'action="/login/"' in html
        )

    @staticmethod
    def _log_page_diagnostics(page_name: str, response: aiohttp.ClientResponse, html_content: str) -> None:
        _LOGGER.debug("%s response: status=%d, url=%s", page_name, response.status, response.url)

    async def login(self) -> bool:
        """Log in and verify the session using the accounts endpoint."""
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
                    _LOGGER.error(
                        "Login was not accepted: %s",
                        html_to_str(html, "#loginForm .errorMessage"),
                    )
                    return False

            try:
                await self.get_debts_accounts()
            except NSKESAPIAuthError:
                return False
            _LOGGER.debug("Login response accepted and session verified")
            return True

        except NSKESAPIConnectionError:
            raise
        except Exception as err:
            raise NSKESAPIConnectionError("Failed to connect to NSKES during login") from err

    async def get_debts_accounts(self) -> dict[str, Any] | None:
        """Fetch accounts data."""
        url = urljoin(API_BASE_URL, API_URL_DEBTS_ACCOUNTS)
        try:
            async with self._session.get(
                url,
                headers={
                    "X-Requested-With": "XMLHttpRequest",
                    "Accept": "application/json, text/javascript, */*; q=0.01",
                },
            ) as response:
                if response.status in (401, 403) or response.url.path.rstrip("/") == "/login":
                    raise NSKESAPIAuthError("NSKES session is not authenticated")
                if response.status != 200:
                    text = await response.text()
                    _LOGGER.error("Failed to fetch debts accounts: %s", text)
                    raise NSKESAPIConnectionError(
                        f"Debts accounts request failed with HTTP status {response.status}"
                    )
                data = await response.json()
                if not isinstance(data, dict) or not isinstance(data.get("items"), list):
                    raise NSKESAPIConnectionError("Invalid debts accounts response")
                return data
        except NSKESAPIConnectionError:
            raise
        except Exception as err:
            raise NSKESAPIConnectionError("Failed to fetch accounts from NSKES") from err

    async def post_meters_readings(self, contract_id: str, readings: list[dict[str, Any]]) -> dict[str, Any] | None:
        # TODO: simulate flag
        url = urljoin(API_BASE_URL, API_URL_POST_METER_READINGS)

    # async def post_meters(self, payload: dict[str, Any]) -> None:
    #     """Submit meter readings using the current authenticated session."""
    #     url = urljoin(API_BASE_URL, API_URL_METERS_SAVE)
    #     try:
    #         async with self._session.post(
    #             url,
    #             data=urlencode(payload, doseq=True),
    #             headers={"Content-Type": "application/x-www-form-urlencoded"},
    #             allow_redirects=False,
    #         ) as response:
    #             _LOGGER.debug("Meter readings POST %s: %s code: %s", response.url, response.status, await response.text())
    #             if response.status >= 400:
    #                 raise NSKESAPIConnectionError(f"Meter submission failed with HTTP status {response.status}")
    #     except (aiohttp.ClientError, TimeoutError) as err:
    #         raise NSKESAPIConnectionError("Failed to connect to NSKES during meter submission") from err

    def _parse_date(self, date_str: str, format_in: str = "%d.%m.%Y") -> str | None:
        """Parse date string and convert to ISO format (YYYY-MM-DD)."""
        try:
            return datetime.strptime(date_str.strip(), format_in).strftime("%Y-%m-%d") if date_str != "" else None
        except (ValueError, AttributeError) as e:
            _LOGGER.warning("Failed to parse date '%s': %s", date_str, e)
            return None
