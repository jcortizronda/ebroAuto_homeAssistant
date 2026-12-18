"""default_env.py — the cloud's own settings for the app: `GET {BFF}/tsp/v1/app/env/defaultEnv`.

Read in the Chery EU app 1.1.0 (static analysis of 07-12-2026): `CommonApiService.getDefaultControlEnv` asks this route through
`HttpUtils.get` — so with the app's common headers (`HttpConfig.headersJson`) and its gateway signature — with no parameters, when
the app has no settings stored yet. `CHApiConfig.setCarControlConfig` then keeps only `id`, `channelId`, `country`, `tspEnv` and
`mapType` of the answer's `data`, and those win over the app's own `.env` (which that build keeps encrypted). So the channel and
the country a Chery account talks with come from here, not from the app (core/brands.py: `channel_id`/`country_id` = None).

The signed `url` is the app's own form: `HttpUtils.request` strips the service segment of the path before signing
(`tsp/v1/app/env/defaultEnv` → `/v1/app/env/defaultEnv`), as the public Chery EU integration also does.

Only the brands whose record lacks the channel or the country call it; Ebro and Omoda/Jaecoo never do.
NOT tried against any cloud yet.
"""
from __future__ import annotations

import re

import requests

from . import ebro_auth as A
from .http import READ_TIMEOUT_S

PATH = "/tsp/v1/app/env/defaultEnv"
SIGNED_URL = "/v1/app/env/defaultEnv"      # what the app signs: the path without its service segment
USER_AGENT = "Dart/3.10 (dart:io)"          # the app is Flutter (Dio on dart:io), as the login's (core/ebro_login.py)
# Channel and country travel in headers, request bodies and the MQTT client id and topic: only short numbers are taken
_SMALL_NUMBER = re.compile(r"\d{1,4}")
# The signing secret of the brand records is the production branch of the app's `headerSignature` (`tspEnv` "0")
PRODUCTION_ENV = "0"


class DefaultEnvError(Exception):
    """The cloud did not give usable settings: no answer, not JSON, or a channel or country missing or malformed. Not a
    RuntimeError on purpose: in EVbro that one means «the cloud refused the password»."""


def headers(*, tenant_code: str, app_version: str, sign_secret: str, sign_nonce: str, dept_id: str,
            accept_language: str = "en-GB", ts_ms: int | None = None) -> dict:
    """The app's common headers (`HttpConfig.headersJson`) plus its gateway signature of `SIGNED_URL` (no values: no `keys`).
    Before any login the app has no token: the OAuth client goes in `Authorization`."""
    signature, ts = A.sign_post(SIGNED_URL, ts_ms, secret=sign_secret, nonce=sign_nonce)
    return {
        "Accept": "application/json, text/plain, */*",
        "Content-Type": "application/json; charset=UTF-8",
        "Accept-Language": accept_language,
        "Accept-Encoding": "gzip, deflate",
        "agent": "android",
        "version": app_version,
        "Authorization": A.APP_BASIC,
        "DEPT-ID": dept_id,
        "TENANT-ID": tenant_code,
        "TENANT-CODE": tenant_code,
        "CLIENT-TOC": "Y",
        "User-Agent": USER_AGENT,
        "nonce": sign_nonce,
        "timestamp": str(ts),
        "url": SIGNED_URL,
        "signature": signature,
    }


def parse(answer) -> dict:
    """{"channel_id", "country_id", "tsp_env"} from the answer: its `data` object (or the top level when there is none).
    `tsp_env` is "" when the cloud does not say. Raises DefaultEnvError when the channel or the country is missing or is not a
    short number."""
    if not isinstance(answer, dict):
        raise DefaultEnvError("the answer is not a JSON object")
    data = answer.get("data") if isinstance(answer.get("data"), dict) else answer
    channel = str(data.get("channelId", "")).strip() if data.get("channelId") is not None else ""
    country = str(data.get("country", "")).strip() if data.get("country") is not None else ""
    if not _SMALL_NUMBER.fullmatch(channel) or not _SMALL_NUMBER.fullmatch(country):
        code = answer.get("code")
        raise DefaultEnvError(f"no channel or country in the answer (code {str(code)[:20]!r})")
    tsp_env = str(data.get("tspEnv", "")).strip() if data.get("tspEnv") is not None else ""
    return {"channel_id": channel, "country_id": country, "tsp_env": tsp_env[:8]}


def fetch(host: str, *, tenant_code: str, app_version: str, sign_secret: str, sign_nonce: str, dept_id: str,
          accept_language: str = "en-GB", timeout: int = READ_TIMEOUT_S) -> dict:
    """GET `{host}/tsp/v1/app/env/defaultEnv`, signed like the app, and its parsed answer (see `parse`).

    Raises DefaultEnvError on a network failure, an answer that is not JSON, or one without a channel and a country. BLOCKING."""
    h = headers(tenant_code=tenant_code, app_version=app_version, sign_secret=sign_secret, sign_nonce=sign_nonce,
                dept_id=dept_id, accept_language=accept_language)
    try:
        response = requests.get(host + PATH, headers=h, timeout=timeout)
    except requests.RequestException as exc:
        raise DefaultEnvError(type(exc).__name__) from exc
    try:
        answer = response.json()
    except ValueError as exc:
        raise DefaultEnvError(f"HTTP {response.status_code}: the answer is not JSON") from exc
    return parse(answer)
