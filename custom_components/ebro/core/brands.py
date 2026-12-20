"""brands.py — the constants of each brand of Chery International's EU «legend» platform, in one place.

Ebro, Omoda/Jaecoo and Chery (Tiggo) in Europe share the same cloud software: the same OAuth login, the same gateway
signature, the same `checkPassword` → `taskId`, the same `/asc/vehicleControl/*` and `/asr/manager/realtime` endpoints and the
same MQTT channel. What changes from one brand to another are the constants below: hosts, tenants, channel, signing secrets,
app id and broker. Everything else in `core/` stays brand-agnostic and reads them from the vehicle's `CoreCtx`.

This module is pure data: it imports nothing from the package, so any module can use it.

Status of each record:
  * `ebro`: exactly the values `core/` has used since July 2026, all of them checked against the real cloud (`verified`).
  * `omoda_jaecoo`: the BFF side (hosts, tenant, channel, signing secrets, version, login, PIN length) read in the brand's
    official app (`eu.jaecoo.app` 1.2.4, static analysis of 07-12-2026); the TSP and MQTT side, which that app keeps in a packed
    layer, from the public integrations (omoda9-ha, MIT). Never tried from here.
  * `chery`: the BFF side read in the brand's official app (`com.chery.eu.chery` 1.1.0, static analysis of 07-12-2026: signing
    secrets, version, login, PIN length); the hosts, the tenant and the TSP and MQTT side, which that app keeps encrypted or
    packed, from the public integrations (Przemko92's chery-ha-integration and omoda9-ha, MIT). Its channel and country are not
    in the record: like the app, EVbro asks the cloud's `defaultEnv` for them when the account is connected and keeps them with
    the account (core/default_env.py, services/cloud_brand.py). Never tried from here.
  * `lepas`: the BFF side read in the brand's official app (`com.chery.eu.lepas` 1.0.4, static analysis of 18-12-2026, its
    `.env.prod` in clear); the TSP and MQTT side, packed as in Chery's app, taken from Chery's record. Never tried from here.
  A value that is not known is `None`; a value that is known but doubtful carries a `[DUDA]` comment. Never fill a gap by guessing.
  `channel_id`/`country_id` = None means «each account's, from the cloud's `defaultEnv`» (`ENV_FIELDS`).
"""
from __future__ import annotations

from dataclasses import dataclass, fields

DEFAULT_BRAND = "ebro"
# The constants a brand may leave to the cloud: `None` in its record = each account's, read from `defaultEnv` when the account is
# connected (core/default_env.py) and passed to `ctx_fields(env=…)`
ENV_FIELDS = ("channel_id", "country_id")
# What `ctx_fields` cannot do without, besides ENV_FIELDS
_REQUIRED = ("bff_host", "tsp_host", "login_tenant_code", "tsp_tenant_id", "tsp_app_id", "tsp_app_secret", "bff_sign_secret",
             "bff_sign_nonce")


class BrandIncomplete(ValueError):
    """The brand lacks a constant without which its cloud cannot be talked to (a host, the tenant, a signing secret…)."""


@dataclass(frozen=True)
class Brand:
    """Every constant that depends on the brand. `None` = not known yet."""

    key: str                              # stable identifier, stored with each account (`ebro_accounts.brand`)
    name: str                             # for the logs and the internal docs, never shown to the user in this phase
    android_package: str                  # the brand's official app, where the constants come from

    # — servers —
    bff_host: str | None                  # BFF: login, PIN, vehicle list (…/api)
    tsp_host: str | None                  # TSP: telemetry and commands
    mqtt_host: str | None                 # the car's MQTT broker (mutual TLS)
    mqtt_port: int | None

    # — tenant and channel —
    login_tenant_code: str | None         # `tenant-code`/`TENANT-ID` of the login and the BFF (numeric)
    tsp_tenant_id: str | None             # `x-TenantId` header of the TSP requests, exactly as sent
    channel_id: str | None                # `channelId` of the BFF/TSP bodies and of the MQTT client id and topics
    country_id: str | None                # `countryId` header of the BFF
    dept_id: str | None                   # `DEPT-ID` header of the signed BFF requests (a country calling code)

    # — TSP body signature (core/tsp_sign.py) —
    tsp_app_id: str | None                # `appId` of every signed TSP body
    tsp_app_secret: str | None            # APP_SECRET of the brand's SDK; the signature uses its even-position characters

    # — BFF gateway signature (core/ebro_auth.py) —
    bff_sign_secret: str | None
    bff_sign_nonce: str | None
    # — marketing routes: SMS code and password reset (core/ebro_reset.py) —
    marketing_sign_secret: str | None
    marketing_nonce: str | None

    # — app identity —
    app_version: str | None               # `version`/`appversion` headers

    # — password login (core/ebro_login.py) —
    # The OAuth client of the token call (`Authorization: Basic …`). core/ebro_login.CLIENT_BASIC sends "legendApp:legendApp"
    # for every brand: a brand with another one would need code, not only data (a test keeps them equal).
    oauth_client: str | None
    # "query": the app's first login (`LoginApiService.passwordLogin`): username and grant in the query string, the password in
    #          the body, by phone only. "body": the current one (`UserService.phonePasswordLogin`/`mailPasswordLogin`): every
    #          field in the form body, with `loginType` and `loginAction`, by phone or by e-mail. None = no password login known.
    login_form: str | None
    login_types: tuple[str, ...]          # what an account can sign in with: "phone", "email"

    # — car control —
    pin_length: int | None                # digits of the car-control PIN

    # — reset with a code (core/ebro_reset.py) —
    # "v2": Ebro's app: the slide puzzle of the cloud, `marketing/v2/…/sendSmsCode`, by phone only. "v3": the apps of the other
    #       brands: Alibaba Cloud's captcha (`getSceneId`), `marketing/v3/…/sendSmsCode` or `sendMailCode` (the code goes to the
    #       account's phone or e-mail). None = EVbro cannot reset this brand's password or PIN.
    reset_flow: str | None

    verified: bool = False                # True only when the whole record has been seen working against the real cloud

    @property
    def tsp_sign_half(self) -> str | None:
        """The half of the app secret the TSP signature uses: its even-position characters (see `tsp_sign.half_secret`)."""
        return None if self.tsp_app_secret is None else self.tsp_app_secret[::2]

    def missing(self) -> list[str]:
        """Names of the constants that are not known (`None`)."""
        return [f.name for f in fields(self) if getattr(self, f.name) is None]

    @property
    def needs_default_env(self) -> bool:
        """True when the channel or the country of this brand is each account's, read from the cloud's `defaultEnv`."""
        return any(getattr(self, name) is None for name in ENV_FIELDS)

    def require_fixed(self) -> None:
        """Raises `BrandIncomplete` when a constant of the record that the cloud cannot do without is unknown (ENV_FIELDS aside:
        they may come from `defaultEnv`)."""
        lacking = [name for name in _REQUIRED if getattr(self, name) is None]
        if lacking:
            raise BrandIncomplete(f"brand {self.key!r} lacks {', '.join(lacking)}")

    def can_sign_in(self) -> bool:
        """True when an account of this brand can sign in with a password and its cars can then be talked to (the channel and
        the country of a brand that leaves them to `defaultEnv` are read when the account is connected)."""
        try:
            self.require_fixed()
        except BrandIncomplete:
            return False
        return self.oauth_client is not None and self.login_form is not None and bool(self.login_types)

    def ctx_fields(self, env: dict | None = None) -> dict:
        """The `CoreCtx` keyword arguments that carry this brand.

        `env`: the account's own `channel_id`/`country_id` (read from `defaultEnv` and stored with the account), used only where
        the record has None: the record's values always win.

        Raises `BrandIncomplete` when a constant the cloud cannot do without is unknown: signing with another brand's secret
        or sending another brand's tenant would never work and could look like an attack to the gateway. `dept_id` and
        `app_version` fall back to the `core/` defaults (empty here) when unknown."""
        self.require_fixed()
        env = env or {}
        channel_id = self.channel_id if self.channel_id is not None else (env.get("channel_id") or None)
        country_id = self.country_id if self.country_id is not None else (env.get("country_id") or None)
        if channel_id is None or country_id is None:
            lacking = [name for name, value in (("channel_id", channel_id), ("country_id", country_id)) if value is None]
            raise BrandIncomplete(f"brand {self.key!r} lacks {', '.join(lacking)}: each account's, from the cloud's defaultEnv")
        return {
            "brand": self.key,
            "bff": self.bff_host,
            "tsp_host": self.tsp_host,
            "channel_id": channel_id,
            "country_id": country_id,
            "tenant_code": self.login_tenant_code,
            "sign_key": self.tsp_sign_half,
            "tsp_app_id": self.tsp_app_id,
            "tsp_tenant_id": self.tsp_tenant_id,
            "bff_sign_secret": self.bff_sign_secret,
            "bff_sign_nonce": self.bff_sign_nonce,
            "marketing_sign_secret": self.marketing_sign_secret or "",
            "marketing_nonce": self.marketing_nonce or "",
            "dept_id": self.dept_id or "",
            "app_version": self.app_version or "",
        }


# Ebro (Spain). Today's values, byte for byte: context.DEFAULT_*, ebro_login.LOGIN_HOST/TENANT_CODE/APP_VERSION,
# tsp_sign.APP_ID/APP_SECRET, ebro_auth.SIGN_SECRET/SIGN_NONCE/DEPT_ID/APP_VERSION, ebro_reset.MARKETING_NONCE.
EBRO = Brand(
    key="ebro",
    name="Ebro",
    android_package="com.ebroauto.eu.ebro",
    bff_host="https://legend.ebroauto.com/api",
    tsp_host="https://tspconsole-eu.ebroauto.com",
    mqtt_host="tspemqx-app-eu.ebroauto.com",
    mqtt_port=8083,
    login_tenant_code="3000010",
    # What the TSP requests really carry: an empty `x-TenantId` (tsp_sign.auth_headers), and none at all on the commands.
    # `context.DEFAULT_TSP_TENANT = "euebro"` is documented there but has never been sent.
    tsp_tenant_id="",
    channel_id="4",
    country_id="1",
    dept_id="34",
    tsp_app_id="euebro-1",
    tsp_app_secret="EqU3E4B6RtO7P8r9otd4879descd5f9g2f7r4rdd2d3d4d9d1d0d8d4dadfw",
    bff_sign_secret="5c7af05e6fbf562842ef483ee96e06a0",
    bff_sign_nonce="chery_legend_h5",
    marketing_sign_secret="5c7af05e6fbf562842ef483ee96e06a0",   # the BFF one: ebro_reset signs with ebro_auth.SIGN_SECRET
    marketing_nonce="chery_legend_marketing",
    app_version="1.0.11",
    oauth_client="legendApp:legendApp",   # core/ebro_login.CLIENT_BASIC, captured from the app on 27-07-2026
    login_form="query",                   # the login captured from the app on 27-07-2026 (core/ebro_login.py)
    login_types=("phone",),
    pin_length=6,                         # the app's keypad takes 6 digits, as core/ebro_account.PIN_LENGTH has always said
    reset_flow="v2",                      # the official app 1.0.11, read on 24-11-2026; the SMS arrives (25-11-2026)
    verified=True,
)

# Omoda and Jaecoo (O&J Automotive Netherlands, app `eu.jaecoo.app`). NOTHING of this record has been tried from EVbro.
# Sources: the brand's official app 1.2.4 (static analysis of 07-12-2026: `.env.prod`, `EncryptUtils.headerSignature`,
# `HttpConfig.headersJson`, the login service and the PIN keypad) for the BFF side; the MIT integration omoda9-ha for the TSP and
# MQTT side, which the app keeps in a packed layer. When the two disagree the app wins. The hosts were checked to resolve on
# 03-12-2026 (the BFF and TSP share the gateway's address with Ebro's).
OMODA_JAECOO = Brand(
    key="omoda_jaecoo",
    name="Omoda / Jaecoo",
    android_package="eu.jaecoo.app",
    bff_host="https://legend-oj.omodaauto.nl/api",            # the app's BFF_SERVICE
    tsp_host="https://tspconsole-eu.cheryinternational.com",   # [DUDA] omoda9-ha's; not readable in the app (packed SDK)
    mqtt_host="tspemqx-app-eu.cheryinternational.com",         # [DUDA] idem; its certificates come from omoda9-ha's bundle
    mqtt_port=8083,
    login_tenant_code="300006",           # the app's TENANT_CODE
    tsp_tenant_id="",                     # [DUDA] what omoda9-ha sends; not readable in the brand's own app
    channel_id="1",                       # the app's CHANNELID (also in the MQTT client id and topic)
    country_id="1",                       # the app's CURRENT_CAR_CONTROL_COUNTRY_ID
    # Not a brand constant: the app sends the user's own country calling code (its default is 33, France). EVbro sends the area
    # code stored with the account (services/cloud_brand.py).
    dept_id=None,
    tsp_app_id="eu-1",                    # [DUDA] omoda9-ha's; not readable in the app (packed SDK)
    tsp_app_secret="EBUJPYr7oDd48C9Te9c755942Y7T48dV293Y4Z931J098X41aYf0",   # [DUDA] idem; half "EUProd89ec59274d23491084af"
    bff_sign_secret="cX5fR8lJ6pK2xD4uH1eK4pY6wA4xO0sK",       # the production branch of the app's headerSignature
    bff_sign_nonce="chery_legend_h5",
    # The app signs its marketing routes (SMS code, password reset) with the same headerSignature: the BFF secret and SHA-256,
    # with this nonce. The secret 5c7af05e… and the MD5 of the public integrations are not in the app at all.
    marketing_sign_secret="cX5fR8lJ6pK2xD4uH1eK4pY6wA4xO0sK",
    marketing_nonce="chery_legend_marketing",
    app_version="1.2.4",                  # the app's versionName on 07-12-2026; it changes with every release
    oauth_client="legendApp:legendApp",   # the app's AUTHENTICATION_SECRET_KEY
    login_form="body",                   # UserService.phonePasswordLogin / mailPasswordLogin of the app
    login_types=("phone", "email"),
    pin_length=6,                         # the app's keypad (PasswordNotifier.add) takes 6 digits
    reset_flow="v3",                      # the same code in the three apps (Chery 1.1.0 read on 18-12-2026)
    verified=False,
)

# Chery (Tiggo, Europe; app `com.chery.eu.chery`). NOTHING of this record has been tried from EVbro. Sources: the brand's official
# app 1.1.0 (static analysis of 07-12-2026: `EncryptUtils.headerSignature`, `HttpConfig.headersJson`, the login service and the PIN
# keypad, all function-identical to the Omoda/Jaecoo app 1.2.4) for what is not marked; that build keeps its `.env` (BFF host,
# tenant, channel, country, OAuth client) encrypted and its TSP/MQTT side in a packed SDK, so those come from the public
# integrations (Przemko92's chery-ha-integration and omoda9-ha, MIT) and carry a [DUDA]. The channel and the country are each
# account's: the app takes them from the cloud's `defaultEnv` at start-up, and so does EVbro when the account is connected (the
# public sources disagree on the channel: 5 or 2).
CHERY = Brand(
    key="chery",
    name="Chery",
    android_package="com.chery.eu.chery",
    bff_host="https://eu-chery.cheryinternational.com/api",   # [DUDA] the integrations'; the app's BFF_SERVICE is encrypted
    tsp_host="https://tspconsole-eu.cheryinternational.com",   # [DUDA] Przemko92's (Omoda/Jaecoo's TSP); packed in the app
    mqtt_host="tspemqx-app-eu.cheryinternational.com",         # [DUDA] Przemko92's; the app ships (encrypted) certificates of it
    mqtt_port=8083,                       # [DUDA] idem
    login_tenant_code="300001",           # [DUDA] Przemko92 and omoda9-ha; the app's TENANT_CODE is encrypted
    tsp_tenant_id="",                     # [DUDA] what Przemko92 sends; packed in the app
    channel_id=None,                      # each account's: `defaultEnv.channelId` (core/default_env.py)
    country_id=None,                      # each account's: `defaultEnv.country`
    # Not a brand constant: the app sends the user's own country calling code (default 33), as Omoda/Jaecoo's
    dept_id=None,
    tsp_app_id="eu-1",                    # [DUDA] Przemko92's (the same as Omoda/Jaecoo); packed in the app
    tsp_app_secret="EBUJPYr7oDd48C9Te9c755942Y7T48dV293Y4Z931J098X41aYf0",   # [DUDA] idem
    bff_sign_secret="cX5fR8lJ6pK2xD4uH1eK4pY6wA4xO0sK",       # the production branch of the app's headerSignature
    bff_sign_nonce="chery_legend_h5",
    # The app signs its marketing routes with the same headerSignature: the BFF secret and SHA-256, with this nonce
    marketing_sign_secret="cX5fR8lJ6pK2xD4uH1eK4pY6wA4xO0sK",
    marketing_nonce="chery_legend_marketing",
    app_version="1.1.0",                  # the app's versionName on 07-12-2026
    oauth_client="legendApp:legendApp",   # [DUDA] Ebro's and Omoda/Jaecoo's; the app's AUTHENTICATION_SECRET_KEY is encrypted
    login_form="body",                    # UserService.phonePasswordLogin / mailPasswordLogin, identical to Omoda/Jaecoo's
    login_types=("phone", "email"),
    pin_length=6,                         # the app's keypad (PasswordNotifier.add) takes 6 digits
    reset_flow="v3",                      # the same code in the three apps (Chery 1.1.0 read on 18-12-2026)
    verified=False,
)

# Lepas (Chery group, Europe; app `com.chery.eu.lepas`). NOTHING of this record has been tried from EVbro. Sources: the brand's
# official app 1.0.4 (static analysis of 18-12-2026), the same build of the same code as the Chery app 1.1.0 (same build number and
# Dart snapshot, the same signing secret and nonces), whose `.env.prod` is in clear: BFF host, tenant and OAuth client. Its TSP and
# MQTT side sits in the same packed SDK as Chery's and ships certificates only for Chery's EU broker, so it takes Chery's values,
# which work on a real Chery car since 09-12-2026 (each one a [DUDA] for Lepas: it may have a TSP appId of its own). The channel
# and the country are each account's, from the cloud's `defaultEnv`, as for Chery (the app's `.env` falls back to 1 and 1).
LEPAS = Brand(
    key="lepas",
    name="Lepas",
    android_package="com.chery.eu.lepas",
    bff_host="https://eu-lepas.cheryinternational.com/api",   # the app's BFF_SERVICE
    tsp_host="https://tspconsole-eu.cheryinternational.com",   # [DUDA] Chery's; packed in the app
    mqtt_host="tspemqx-app-eu.cheryinternational.com",         # [DUDA] Chery's; the only EU broker the app ships certificates for
    mqtt_port=8083,                       # [DUDA] Chery's
    login_tenant_code="3000011",          # the app's TENANT_CODE (Ebro's is 3000010)
    tsp_tenant_id="",                     # [DUDA] Chery's; packed in the app
    channel_id=None,                      # each account's: `defaultEnv.channelId` (the app's .env: 1)
    country_id=None,                      # each account's: `defaultEnv.country` (the app's .env: 1)
    dept_id=None,                         # the user's own country calling code, as Chery's and Omoda/Jaecoo's
    tsp_app_id="eu-1",                    # [DUDA] Chery's; packed in the app
    tsp_app_secret="EBUJPYr7oDd48C9Te9c755942Y7T48dV293Y4Z931J098X41aYf0",   # [DUDA] idem
    bff_sign_secret="cX5fR8lJ6pK2xD4uH1eK4pY6wA4xO0sK",       # the production secret, present in the app's code
    bff_sign_nonce="chery_legend_h5",
    marketing_sign_secret="cX5fR8lJ6pK2xD4uH1eK4pY6wA4xO0sK",
    marketing_nonce="chery_legend_marketing",
    app_version="1.0.4",                  # the app's versionName on 18-12-2026
    oauth_client="legendApp:legendApp",   # the app's AUTHENTICATION_SECRET_KEY
    login_form="body",                    # the same code as Chery's (UserService.phonePasswordLogin / mailPasswordLogin)
    login_types=("phone", "email"),
    pin_length=6,                         # [DUDA] the same keypad code as Chery's; not read again
    reset_flow="v3",                      # the same code in the three apps (Chery 1.1.0 read on 18-12-2026)
    verified=False,
)

BRANDS: dict[str, Brand] = {b.key: b for b in (EBRO, OMODA_JAECOO, CHERY, LEPAS)}


def get(key: str | None) -> Brand:
    """The record of a brand. An empty key is Ebro (the accounts made before brands existed); an unknown one raises KeyError."""
    return BRANDS[key or DEFAULT_BRAND]
