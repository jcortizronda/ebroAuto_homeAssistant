"""ebro_reset.py — Resetting the Ebro account's password or PIN with a code by SMS, as the official app does it.

Read from the official app 1.0.11 (24-11-2026): `UserService.sendSmsCode` / `canSendCode`, `CHCaptcha` (chery_droplet),
`RusApiService.smsCheck` / `retrievePassword` and `LoginApiService.resetPassword`. The cloud refuses the SMS without the captcha
(24-11-2026: «Le informazioni del codice di verifica non possono essere vuote»); `code/create` answered with the puzzle.
The rest NOT yet tried against the real cloud.

1. Captcha («block puzzle»): `POST {BFF}/code/create?captchaType=blockPuzzle` gives the background, the piece, a `token` and a
   `secretKey`. The user slides the piece; `POST {BFF}/code/check?captchaType=blockPuzzle&pointJson=…&token=…` with the position
   `{"x": <px on a 310 px wide image>, "y": 5}` AES-ECB encrypted with the `secretKey`. The proof for the SMS is
   AES(`token---{position}`), the same way.
2. SMS: `POST {BFF}/marketing/v2/app/code/sendSmsCode`, a form with `mobile`, `module`, `areaCode` and `captchaVerification`, signed
   with the first three (`nonce = chery_legend_marketing`).
3. PIN: `tsp/v1/app/cpm/smsCheck` with the code, then `tsp/v1/app/cpm/retrievePassword` with the new PIN (no taskId).
   Password: `marketing/v1/user/user/passwd` with everything in the query string, signed with `areaCode` and `mobile`.

The other brands of the platform (Omoda/Jaecoo, Chery, Lepas: `Brand.reset_flow == "v3"`) do it the way their apps do (the Chery
app 1.1.0, read on 18-12-2026; the three apps are one build). NONE of this has been tried against their clouds:

1. Captcha: Alibaba Cloud's. `POST {BFF}/marketing/v3/app/code/getSceneId` (empty JSON body, marketing signature) gives `sceneId`,
   `prefix` and `encryptedSceneId`; the user solves Alibaba's captcha in the browser with them, and Alibaba's `captchaVerifyParam`
   is the `captchaVerification` of the next step, as it is.
2. The code: by SMS with `marketing/v3/app/code/sendSmsCode` (the v2 form and signature), or, for an account that signs in by e-mail,
   by e-mail with `marketing/v3/app/code/sendMailCode` (a form with `email`, `module` and `captchaVerification`, all three signed,
   with the BFF nonce). The password's module is `APP-SMS-RESET` (Ebro's app: `APP-UPDATE-PASSWD`); the PIN's, `TSP-UPDATE-PASSWD`.
3. PIN: `smsCheck` as above, or by e-mail `tsp/v1/app/cpm/mailCheck` (a form with `email`, sm4(code), `needDecode` "0", all
   signed, the BFF nonce); then `retrievePassword` as above. Password: `user/user/passwd` as above, or by e-mail
   `marketing/v1/user/emailResetPassword` (a form with `email`, sm4(code), `needDecode` 0 and the AES password, all signed with the
   BFF nonce, url `/v1/user/emailResetPassword`).
"""
from __future__ import annotations

import base64
import json

from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
import requests

from . import ebro_auth as A, wake
from .ebro_login import aes_encrypt_password
from .http import WRITE_TIMEOUT_S, _as_dict, bff_post

CAPTCHA_TYPE = "blockPuzzle"
CAPTCHA_WIDTH = 310                     # the app draws the background 310 px wide; `x` is measured on it
CAPTCHA_Y = 5
MARKETING_NONCE = "chery_legend_marketing"
SMS_PATH = "marketing/v2/app/code/sendSmsCode"
MODULE_PIN = "TSP-UPDATE-PASSWD"
MODULE_PASSWORD = "APP-UPDATE-PASSWD"
SMS_CHECK_PATH = "/tsp/v1/app/cpm/smsCheck"
RETRIEVE_PIN_PATH = "/tsp/v1/app/cpm/retrievePassword"
RESET_PASSWORD_PATH = "/marketing/v1/user/user/passwd"
RESET_PASSWORD_SIGNED_URL = "/v1/user/user/passwd"      # what the app signs (`FindPasswordViewModel.findPassword`)
# The other brands' apps ("v3", see the module's docstring)
SCENE_PATH = "marketing/v3/app/code/getSceneId"
SMS_PATH_V3 = "marketing/v3/app/code/sendSmsCode"
MAIL_PATH = "marketing/v3/app/code/sendMailCode"
MODULE_PASSWORD_V3 = "APP-SMS-RESET"
MAIL_CHECK_PATH = "tsp/v1/app/cpm/mailCheck"
EMAIL_RESET_PASSWORD_PATH = "marketing/v1/user/emailResetPassword"
EMAIL_RESET_PASSWORD_SIGNED_URL = "/v1/user/emailResetPassword"
CAPTCHA_REGION = "sgp"                  # the region the apps start Alibaba's captcha with (Singapore)


def _marketing(ctx) -> tuple[str, str]:
    """The brand's secret and nonce for the marketing routes; without them, Ebro's (the BFF secret and `MARKETING_NONCE`)."""
    return (getattr(ctx, "marketing_sign_secret", "") or A.SIGN_SECRET, getattr(ctx, "marketing_nonce", "") or MARKETING_NONCE)


def _bff_signing(ctx) -> tuple[str, str]:
    """The brand's BFF secret and nonce (the routes the apps sign with `headerSignature`'s default nonce)."""
    return (getattr(ctx, "bff_sign_secret", "") or A.SIGN_SECRET, getattr(ctx, "bff_sign_nonce", "") or A.SIGN_NONCE)


def is_v3(ctx) -> bool:
    """Whether the account's brand resets the way the other brands' apps do (Alibaba's captcha, the v3 routes)."""
    from .brands import BRANDS
    brand = BRANDS.get(getattr(ctx, "brand", "") or "ebro")
    return brand is not None and brand.reset_flow == "v3"


def password_module(ctx) -> str:
    return MODULE_PASSWORD_V3 if is_v3(ctx) else MODULE_PASSWORD


def _signed_form(ctx, path: str, signed_url: str, values: dict, extra: dict, secret: str, nonce: str) -> dict:
    """POST a multipart form whose `values` the app signs (with `signed_url`), plus `extra` fields that are sent but not signed."""
    sig, ts, keys = A.sign_values(signed_url, values, secret=secret, nonce=nonce)
    headers = _bearer(ctx, "/" + path)
    headers.pop("Content-Type", None)                    # a multipart form: `requests` writes its own
    headers.update({"signature": sig, "nonce": nonce, "url": signed_url, "timestamp": str(ts), "keys": keys})
    form = {**values, **extra}
    response = requests.post(ctx.bff + "/" + path, headers=headers, files={k: (None, str(v)) for k, v in form.items()},
                             timeout=WRITE_TIMEOUT_S)
    return _as_dict(response)


def _bearer(ctx, path: str, **kw) -> dict:
    return A.headers_post(path, ctx=ctx, extra={"Authorization": f"Bearer {wake._access_token(ctx)}",
                                                "Accept": "application/json, text/plain, */*"}, **kw)


def captcha_encrypt(text: str, secret_key: str) -> str:
    """`CHBlockPuzzleCaptchaModel.encode`: AES-ECB, PKCS7, key = the `secretKey` text, Base64. Without a key, the text as it is."""
    if not secret_key:
        return text
    cipher = AES.new(secret_key.encode(), AES.MODE_ECB)
    return base64.b64encode(cipher.encrypt(pad(text.encode(), 16))).decode()


def _point(x: float) -> str:
    """The position as the app's `jsonEncode` writes it: no spaces, `x` a double, `y` an int."""
    return json.dumps({"x": float(x), "y": CAPTCHA_Y}, separators=(",", ":"))


def _captcha_post(ctx, path: str, params: dict) -> dict:
    headers = _bearer(ctx, path)
    headers["Content-Type"] = "application/json; charset=UTF-8"
    answer = _as_dict(requests.post(ctx.bff + path, params=params, headers=headers, data="{}", timeout=WRITE_TIMEOUT_S))
    data = answer.get("data") if isinstance(answer.get("data"), dict) else answer
    return data or {}


def captcha_create(ctx) -> dict:
    """A new puzzle: {"background", "piece" (Base64 PNG), "token", "secret_key"}, or {} if the cloud gave none. BLOCKING."""
    data = _captcha_post(ctx, "/code/create", {"captchaType": CAPTCHA_TYPE})
    rep = data.get("repData") if isinstance(data.get("repData"), dict) else {}
    if data.get("repCode") != "0000" or not rep.get("token"):
        return {}
    return {"background": rep.get("originalImageBase64") or "", "piece": rep.get("jigsawImageBase64") or "",
            "token": rep["token"], "secret_key": rep.get("secretKey") or ""}


def captcha_check(ctx, token: str, secret_key: str, x: float) -> str | None:
    """Check where the piece was left. Returns the proof for the SMS (`captchaVerification`), or None if it does not fit. BLOCKING."""
    point = _point(x)
    data = _captcha_post(ctx, "/code/check", {"captchaType": CAPTCHA_TYPE, "pointJson": captcha_encrypt(point, secret_key),
                                              "token": token})
    if data.get("repCode") != "0000":
        return None
    return captcha_encrypt(f"{token}---{point}", secret_key)


def send_sms_code(ctx, phone: str, area_code: str, module: str, verification: str) -> dict:
    """Ask the cloud to send the code by SMS (`v2` for Ebro, `v3` for the other brands; the same form). Returns its JSON
    (`code == 0` = sent). BLOCKING."""
    path = SMS_PATH_V3 if is_v3(ctx) else SMS_PATH
    secret, nonce = _marketing(ctx)
    return _signed_form(ctx, path, path, {"mobile": phone, "module": module, "areaCode": area_code},
                        {"captchaVerification": verification}, secret, nonce)


def captcha_scene(ctx) -> dict:
    """The other brands: what Alibaba's captcha starts with, {"scene_id", "prefix", "encrypted_scene_id"}, or {} if the cloud gave
    none. BLOCKING."""
    secret, nonce = _marketing(ctx)
    sig, ts, _keys = A.sign_values(SCENE_PATH, {}, secret=secret, nonce=nonce)
    headers = _bearer(ctx, "/" + SCENE_PATH)
    headers.update({"Content-Type": "application/json; charset=UTF-8", "signature": sig, "nonce": nonce, "url": SCENE_PATH,
                    "timestamp": str(ts)})
    answer = bff_post(ctx, "/" + SCENE_PATH, {}, headers=headers)
    data = answer.get("data") if isinstance(answer.get("data"), dict) else {}
    scene = {"scene_id": str(data.get("sceneId") or ""), "prefix": str(data.get("prefix") or ""),
             "encrypted_scene_id": str(data.get("encryptedSceneId") or "")}
    return scene if succeeded(answer) and (scene["scene_id"] or scene["encrypted_scene_id"]) else {}


def send_mail_code(ctx, email: str, module: str, verification: str) -> dict:
    """The other brands, an account that signs in by e-mail: the code by e-mail. Returns the cloud's JSON (`code == 0` = sent).
    BLOCKING."""
    secret, nonce = _bff_signing(ctx)
    return _signed_form(ctx, MAIL_PATH, MAIL_PATH, {"email": email, "module": module, "captchaVerification": verification}, {},
                        secret, nonce)


def reset_pin(ctx, tuid, phone: str, area_code: str, code: str, new_pin: str) -> tuple[dict, dict | None]:
    """Check the SMS code and set the new PIN. Returns (smsCheck's answer, retrievePassword's answer or None when the code was
    refused). BLOCKING."""
    from .taskid import encode_pin

    json_headers = {"Content-Type": "application/json; charset=UTF-8"}
    check = bff_post(ctx, SMS_CHECK_PATH, {"phone": phone, "captcha": code, "areaCode": area_code, "module": MODULE_PIN},
                     headers=_bearer(ctx, SMS_CHECK_PATH) | json_headers)
    if not succeeded(check):
        return check, None
    body = {"tUserId": str(tuid), "channelId": ctx.channel_id, "vin": ctx.vin, "password": encode_pin(new_pin), "needDecode": 0}
    return check, bff_post(ctx, RETRIEVE_PIN_PATH, body, headers=_bearer(ctx, RETRIEVE_PIN_PATH) | json_headers)


def reset_password(ctx, phone: str, area_code: str, code: str, new_password: str) -> dict:
    """Set a new password with the SMS code. Returns the cloud's JSON (`code == 0` = changed). BLOCKING."""
    secret, nonce = _marketing(ctx)
    sig, ts, keys = A.sign_values(RESET_PASSWORD_SIGNED_URL, {"areaCode": area_code, "mobile": phone}, secret=secret, nonce=nonce)
    headers = _bearer(ctx, RESET_PASSWORD_PATH)
    headers.update({"Content-Type": "application/json; charset=UTF-8", "signature": sig, "nonce": nonce,
                    "url": RESET_PASSWORD_SIGNED_URL, "timestamp": str(ts), "keys": keys})
    params = {"mobile": phone, "code": A.sm4_code(code), "needDecode": 0, "password": aes_encrypt_password(new_password),
              "areaCode": area_code}
    return bff_post(ctx, RESET_PASSWORD_PATH, {}, headers=headers, params=params)


def reset_pin_by_email(ctx, tuid, email: str, code: str, new_pin: str) -> tuple[dict, dict | None]:
    """The other brands, an account that signs in by e-mail: check the e-mailed code (`mailCheck`) and set the new PIN. Returns
    (mailCheck's answer, retrievePassword's answer or None when the code was refused). BLOCKING."""
    from .taskid import encode_pin

    secret, nonce = _bff_signing(ctx)
    check = _signed_form(ctx, MAIL_CHECK_PATH, MAIL_CHECK_PATH, {"email": email, "code": A.sm4_code(code), "needDecode": "0"}, {},
                         secret, nonce)
    if not succeeded(check):
        return check, None
    body = {"tUserId": str(tuid), "channelId": ctx.channel_id, "vin": ctx.vin, "password": encode_pin(new_pin), "needDecode": 0}
    json_headers = {"Content-Type": "application/json; charset=UTF-8"}
    return check, bff_post(ctx, RETRIEVE_PIN_PATH, body, headers=_bearer(ctx, RETRIEVE_PIN_PATH) | json_headers)


def reset_password_by_email(ctx, email: str, code: str, new_password: str) -> dict:
    """The other brands, an account that signs in by e-mail: set a new password with the e-mailed code. Returns the cloud's JSON
    (`code == 0` = changed). BLOCKING."""
    secret, nonce = _bff_signing(ctx)
    values = {"email": email, "code": A.sm4_code(code), "needDecode": 0, "password": aes_encrypt_password(new_password)}
    return _signed_form(ctx, EMAIL_RESET_PASSWORD_PATH, EMAIL_RESET_PASSWORD_SIGNED_URL, values, {}, secret, nonce)


def succeeded(answer: dict) -> bool:
    """`code` 0 (marketing) or one of the TSP's «ok» spellings."""
    code = str(answer.get("code", "")).strip()
    return answer.get("success") is True or code in ("0", "200", "A00000")


def refusal(answer: dict) -> str:
    text = str(answer.get("msg") or answer.get("message") or answer.get("code") or answer.get("_raw") or "").strip()
    return text.split("access_token")[0].strip()[:160]
