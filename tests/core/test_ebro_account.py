"""Tests de las funciones de la cuenta portadas de EVbro: `ebro_account`, `ebro_reset` y la
firma con valores de `ebro_auth`.

La integración no las usa todavía (no hay entidades ni servicios para ellas): se portaron para
que el `core/` siga siendo el mismo que el de EVbro. Estado de validación contra la nube real,
según EVbro: cambiar la contraseña y el apodo, probados; cambiar el PIN con `scene = 2`,
probado; el restablecimiento por SMS, solo el envío del SMS.
"""

from __future__ import annotations

import hashlib
import json
from unittest.mock import patch

import pytest

from custom_components.ebro.core import ebro_account, ebro_auth, ebro_reset, http, taskid
from custom_components.ebro.core.context import CoreCtx

FROZEN = "2026-01-15 12:00:00+00:00"


@pytest.fixture
def ctx(tmp_path) -> CoreCtx:
    return CoreCtx(vin="LXXXXXXXXXXXXXXXX", tuserid="tu", pin="123456",
                   token_path=str(tmp_path / "t.json"), taskid_file=str(tmp_path / "x"))


@pytest.mark.parametrize(
    ("clave", "vale"),
    [
        ("abcd123!", True),
        ("abcdefgh12345678!", False),   # 17 caracteres
        ("abc12!", False),              # 6
        ("12345678!", False),           # sin letra
        ("abcdefgh!", False),           # sin dígito
        ("abcdefgh1", False),           # sin carácter especial
    ],
)
def test_regla_de_la_contrasena_nueva(clave: str, vale: bool) -> None:
    assert ebro_account.password_format_ok(clave) is vale


@pytest.mark.parametrize(("pin", "vale"), [("123456", True), ("12345", False), ("12345a", False), ("１２３４５６", False)])
def test_formato_del_pin(pin: str, vale: bool) -> None:
    assert ebro_account.pin_format_ok(pin) is vale


def test_sign_values_sin_valores_es_la_firma_de_un_post() -> None:
    assert ebro_auth.sign_values("/x", {}, ts_ms=1) == (*ebro_auth.sign_post("/x", 1), "")


def test_sign_values_con_valores_firma_en_el_orden_del_mapa() -> None:
    valores = {"vin": "V", "defaultFlag": True, "nickname": None, "n": 3}
    firma, ts, keys = ebro_auth.sign_values("/p", valores, ts_ms=7)
    base = f"{ebro_auth.SIGN_SECRET}{ebro_auth.SIGN_NONCE}/p7[V,true,null,3]"
    assert firma == hashlib.sha256(base.encode()).hexdigest()
    assert (ts, keys) == (7, "vin,defaultFlag,nickname,n")


@pytest.mark.freeze_time(FROZEN)
def test_headers_post_con_valores_lleva_la_cabecera_keys(ctx: CoreCtx) -> None:
    con = ebro_auth.headers_post("/p", ctx=ctx, values={"a": 1, "b": 2})
    sin = ebro_auth.headers_post("/p", ctx=ctx)
    assert con["keys"] == "a,b" and con["signature"] != sin["signature"]
    assert "keys" not in sin


@pytest.mark.freeze_time(FROZEN)
def test_el_idioma_de_las_peticiones_sale_del_contexto(ctx: CoreCtx) -> None:
    assert ebro_auth.headers_post("/p", ctx=ctx)["Accept-Language"] == "it-IT"
    ctx.accept_language = "es-ES"
    assert ebro_auth.headers_post("/p", ctx=ctx)["Accept-Language"] == "es-ES"


def test_bff_post_manda_los_params_en_la_query(ctx: CoreCtx) -> None:
    with patch.object(http.requests, "post") as post:
        post.return_value.json.return_value = {"code": 0}
        http.bff_post(ctx, "/p", {}, headers={}, params={"client_id": "bigapp"})
    assert post.call_args[1]["params"] == {"client_id": "bigapp"}


def test_bff_request_put_lleva_cuerpo_json(ctx: CoreCtx) -> None:
    with patch.object(http.requests, "request") as request:
        request.return_value.json.return_value = {"code": 0}
        assert http.bff_request(ctx, "PUT", "/p", headers={"h": "1"}, body={"vin": "V"}) == {"code": 0}
    args, kwargs = request.call_args
    assert args[:2] == ("PUT", ctx.bff + "/p")
    assert json.loads(kwargs["data"]) == {"vin": "V"}
    assert kwargs["headers"]["Content-Type"].startswith("application/json")


def test_captcha_encrypt_sin_clave_devuelve_el_texto() -> None:
    assert ebro_reset.captcha_encrypt('{"x":1.0,"y":5}', "") == '{"x":1.0,"y":5}'
    assert ebro_reset.captcha_encrypt("t", "0123456789abcdef") != "t"


def test_change_pin_pide_el_taskid_de_los_ajustes_del_coche(ctx: CoreCtx) -> None:
    """Con el taskId de las órdenes (scene 0) la nube contestó A00089; con scene 2 funcionó."""
    with (
        patch.object(taskid, "mint_with_pin", return_value="T") as mint,
        patch.object(ebro_account.wake, "_access_token", return_value="AT"),
        patch.object(ebro_account, "bff_post", return_value={"code": "0"}) as post,
    ):
        ebro_account.change_pin(ctx, "tu", "111111", "222222")

    assert mint.call_args[0][1:] == ("tu", "111111", taskid.SCENE_CAR_SETTINGS)
    cuerpo = post.call_args[0][2]
    assert cuerpo["taskId"] == "T" and cuerpo["newPassword"] == taskid.encode_pin("222222")
    assert "111111" not in json.dumps(cuerpo)


def test_cambiar_la_contrasena_cifra_las_dos(ctx: CoreCtx) -> None:
    with (
        patch.object(ebro_account.wake, "_access_token", return_value="AT"),
        patch.object(ebro_account, "bff_post", return_value={"code": 0}) as post,
    ):
        respuesta = ebro_account.change_password(ctx, "vieja", "nueva")

    assert ebro_account.accepted(respuesta)
    cuerpo = post.call_args[0][2]
    assert "vieja" not in json.dumps(cuerpo) and "nueva" not in json.dumps(cuerpo)
    assert post.call_args[1]["params"] == {"client_id": "bigapp"}


def test_el_motivo_de_un_rechazo_no_lleva_tokens() -> None:
    assert ebro_account.refusal({"msg": "fallo access_token=SECRETO"}) == "fallo"
    assert ebro_reset.refusal({"msg": "x" * 300}) == "x" * 160
    assert ebro_reset.succeeded({"code": "A00000"}) and not ebro_reset.succeeded({"code": "1"})
