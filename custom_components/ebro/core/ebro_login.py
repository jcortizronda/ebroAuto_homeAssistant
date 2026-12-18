"""ebro_login.py — Login y refresco del token para la plataforma Chery "legend" (marca Ebro, EU).

Receta VERIFICADA de extremo a extremo (2026-07-27) capturando el login real de la app
(reFlutter+WireGuard) y replicándola desde Python (HTTP 200, access_token+refresh_token).
AUTÓNOMO: el usuario inicia sesión una vez con teléfono+contraseña, luego el token se renueva
solo con el refresh_token (< 12h de validez).

Constantes VERIFICADAS (POST https://legend.ebroauto.com/api/auth/oauth2/token):
  - cliente OAuth : Basic base64("legendApp:legendApp")
  - tenant-code / tenant-id : "3000010"   (NB: NO "euebro" — euebro es solo el x-TenantId del TSP)
  - dept-id : "34" (código de país), client-toc : "Y", version : "1.0.11", agent : "android"
  - NINGUNA firma de gateway en oauth2/token (nada de signature/nonce/url/keys)
  - password : AES-CBC/PKCS7, key = IV = "w9R8Ag1KiL0pvMHc", base64 → enviada en el BODY (password=..)
  - username : "<areaCode>_<mobile>"  ej. "34_637929347"
  - grant_type / scope en QUERY STRING
"""
from __future__ import annotations

import base64

from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
import requests

from .http import WRITE_TIMEOUT_S

LOGIN_HOST = "https://legend.ebroauto.com/api"
OAUTH_PATH = "/auth/oauth2/token"
CLIENT_BASIC = "Basic " + base64.b64encode(b"legendApp:legendApp").decode()

TENANT_CODE = "3000010"            # tenant del login (numérico) — distinto del x-TenantId TSP "euebro"
_PWD_KEY = b"w9R8Ag1KiL0pvMHc"     # clave AES-128 == IV (paquete Dart `encrypt`, modo CBC)
APP_VERSION = "1.0.11"

# Trozo del cuerpo que se incluye en el mensaje de error cuando la respuesta no es JSON:
# suficiente para ver qué contestó el servidor, sin volcar una página entera en el log.
_ERROR_SNIPPET_LEN = 150


class LoginUnavailable(ConnectionError):
    """El servidor de login no ha contestado nada sobre las credenciales: un 5xx, un 429 o una
    página que no es JSON (la página de error de una pasarela). Es un fallo de red, nunca una
    contraseña rechazada: tomarlo por una daba la sesión por perdida hasta reautenticar y
    quemaba un refresh_token que seguía siendo bueno."""


def aes_encrypt_password(plaintext: str) -> str:
    """Replica EncryptUtils.aesEncrypt: AES-CBC/PKCS7(key=IV=_PWD_KEY) → base64."""
    c = AES.new(_PWD_KEY, AES.MODE_CBC, _PWD_KEY)
    return base64.b64encode(c.encrypt(pad(plaintext.encode("utf-8"), 16))).decode()


def _headers(area_code: str = "34", tenant_code: str = TENANT_CODE, app_version: str = APP_VERSION,
             accept_language: str = "es-ES") -> dict:
    """Cabeceras del login. Por defecto las de Ebro; otra marca pasa su tenant y su versión."""
    return {
        "Authorization": CLIENT_BASIC,
        "content-type": "application/x-www-form-urlencoded",
        "user-agent": "Dart/3.10 (dart:io)",
        "accept": "application/json, text/plain, */*",
        "accept-language": accept_language,
        "tenant-code": tenant_code,
        "tenant-id": tenant_code,
        "dept-id": area_code,
        "client-toc": "Y",
        "version": app_version,
        "agent": "android",
    }


def _extract(j: dict) -> dict | None:
    d = j.get("data") if isinstance(j.get("data"), dict) else j
    at = d.get("access_token")
    if not at:
        return None
    return {"access_token": at, "refresh_token": d.get("refresh_token"),
            "token_type": d.get("token_type"), "expires_in": d.get("expires_in"), "raw": j}


def _oauth_post(params: dict, *, body: dict | None = None, area_code: str, host: str,
                error_key: str, tenant_code: str = TENANT_CODE, app_version: str = APP_VERSION,
                accept_language: str = "es-ES") -> tuple[bool, dict | str]:
    """El POST a `oauth2/token`, su parseo y la extracción del token.

    Los dos grants (contraseña y refresh_token) comparten endpoint, cabeceras, manejo del
    cuerpo no-JSON y forma del error: solo cambian los parámetros del query string, si hay
    body, y bajo qué clave viene el detalle del fallo (`key` en el login, `error` en el
    refresco). Estaban escritos dos veces enteros.
    """
    # `data` solo cuando hay cuerpo: el grant de refresco NO lleva ninguno, y pasarlo como
    # `None` — aunque `requests` lo trate igual — borraría esa garantía de la llamada.
    extra = {"data": body} if body is not None else {}
    headers = _headers(area_code, tenant_code, app_version, accept_language)
    r = requests.post(host + OAUTH_PATH, params=params, headers=headers,
                      timeout=WRITE_TIMEOUT_S, **extra)
    try:
        j = r.json()
    except Exception:
        j = None
    tok = _extract(j) if isinstance(j, dict) else None
    if tok:
        return True, tok
    if not isinstance(j, dict) or r.status_code >= 500 or r.status_code == 429:
        raise LoginUnavailable(f"HTTP {r.status_code}: {r.text[:_ERROR_SNIPPET_LEN]}")
    return False, f"HTTP {r.status_code}: {j.get('msg') or j.get(error_key) or j}"


def password_login(mobile: str, password: str, area_code: str = "34",
                   host: str = LOGIN_HOST, tenant_code: str = TENANT_CODE,
                   app_version: str = APP_VERSION,
                   accept_language: str = "es-ES") -> tuple[bool, dict | str]:
    """Login teléfono+contraseña. `mobile` = solo el número; `area_code` ej. "34" (España).
    Devuelve (True, {access_token, refresh_token,...}) o (False, mensaje) si el servidor rechaza
    las credenciales. Lanza `LoginUnavailable` (o un error de red) cuando el servidor no ha
    contestado nada sobre ellas."""
    return _oauth_post(
        {"username": f"{area_code}_{mobile}", "grant_type": "password", "scope": "server"},
        body={"password": aes_encrypt_password(password)},
        area_code=area_code, host=host, error_key="key", tenant_code=tenant_code,
        app_version=app_version, accept_language=accept_language)


def refresh_token(refresh_tok: str, area_code: str = "34",
                  host: str = LOGIN_HOST, tenant_code: str = TENANT_CODE,
                  app_version: str = APP_VERSION,
                  accept_language: str = "es-ES") -> tuple[bool, dict | str]:
    """Renueva con el grant refresh_token (sin contraseña). Devuelve nuevo access+refresh.
    Es el mismo para todas las marcas, con su host, tenant, versión y `dept-id`."""
    return _oauth_post(
        {"grant_type": "refresh_token", "refresh_token": refresh_tok, "scope": "server"},
        area_code=area_code, host=host, error_key="error", tenant_code=tenant_code,
        app_version=app_version, accept_language=accept_language)


# ───────────────────── login «de cuerpo» (Omoda/Jaecoo y Chery) ─────────────────────
# Leído en la app de Omoda/Jaecoo 1.2.4 (`UserService.phonePasswordLogin` / `mailPasswordLogin`):
# el mismo endpoint, cliente OAuth, cabeceras y AES que Ebro, SIN firma de pasarela, pero todo
# en el cuerpo del formulario y por teléfono o por correo. NO probado contra ninguna nube.
# [DUDA] `needDecode`: la app manda 0 con la contraseña cifrada; una integración pública manda 1
# y dice que le funciona.
LOGIN_TYPES = ("phone", "email")
_FORM_LOGIN_TYPE = {"phone": "mobile", "email": "email"}


def form_password_login(identifier: str, password: str, area_code: str, *, login_type: str = "phone",
                        host: str, tenant_code: str, app_version: str,
                        accept_language: str = "en-GB") -> tuple[bool, dict | str]:
    """Login con contraseña de una marca con login «body». `identifier` = el número (sin
    prefijo) o el correo. Devuelve lo mismo que `password_login`."""
    if login_type not in LOGIN_TYPES:
        raise ValueError(f"tipo de login desconocido {login_type!r}")
    username = identifier if login_type == "email" else f"{area_code}_{identifier}"
    body = {
        "password": aes_encrypt_password(password),
        "username": username,
        "needDecode": "0",
        "scope": "server",
        "grant_type": "password",
        "loginType": _FORM_LOGIN_TYPE[login_type],
        "loginAction": "1",
    }
    return _oauth_post({}, body=body, area_code=area_code, host=host, error_key="key",
                       tenant_code=tenant_code, app_version=app_version,
                       accept_language=accept_language)
