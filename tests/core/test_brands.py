"""Tests de `core/brands.py` y de que las constantes salgan del contexto (traspaso de EVbro, E).

La garantía principal: para Ebro no cambia NI UN BYTE. Un contexto construido desde el registro
`ebro` tiene que producir exactamente los goldens fijados antes del traspaso
(`test_goldens.py`). Las otras marcas no se han probado contra ninguna nube desde aquí: lo que
se comprueba es que llevan SUS constantes y nunca las de Ebro.
"""

from __future__ import annotations

import base64
import json
from unittest.mock import patch

import pytest

from custom_components.ebro.core import (
    brands,
    context,
    ebro_auth,
    ebro_login,
    ebro_reset,
    http,
    tsp_sign,
)
from custom_components.ebro.core.context import CoreCtx

from . import test_goldens as goldens

FROZEN = "2026-01-15 12:00:00+00:00"


def _ctx(marca: brands.Brand, **env) -> CoreCtx:
    return CoreCtx(vin="LXXXXXXXXXXXXXXXX", tuserid="tu", pin="123456",
                   token_path="/nonexistent/t.json", taskid_file="/dev/null",
                   **marca.ctx_fields(env=env or None))


def test_el_registro_ebro_tiene_los_valores_de_siempre_del_core() -> None:
    e = brands.EBRO
    assert (e.bff_host, e.tsp_host, e.channel_id, e.country_id, e.login_tenant_code) == (
        context.DEFAULT_BFF, context.DEFAULT_TSP_HOST, context.DEFAULT_CHANNEL_ID,
        context.DEFAULT_COUNTRY_ID, context.DEFAULT_TENANT_CODE,
    )
    assert e.tsp_app_id == tsp_sign.APP_ID and e.tsp_app_secret == tsp_sign.APP_SECRET
    assert e.tsp_sign_half == tsp_sign.HALF
    assert (e.bff_sign_secret, e.bff_sign_nonce) == (ebro_auth.SIGN_SECRET, ebro_auth.SIGN_NONCE)
    assert e.dept_id == ebro_auth.DEPT_ID and e.app_version == ebro_auth.APP_VERSION
    assert e.app_version == ebro_login.APP_VERSION and e.bff_host == ebro_login.LOGIN_HOST
    assert e.marketing_nonce == ebro_reset.MARKETING_NONCE
    assert e.pin_length == 6


def test_un_contexto_sin_marca_es_de_ebro() -> None:
    assert CoreCtx().brand == brands.DEFAULT_BRAND == "ebro"
    assert brands.get(None) is brands.get("") is brands.EBRO


@pytest.mark.freeze_time(FROZEN)
def test_un_contexto_de_ebro_manda_los_mismos_bytes_que_antes() -> None:
    """Los goldens de antes del traspaso, con el contexto construido DESDE el registro."""
    ctx = _ctx(brands.EBRO)
    goldens.test_las_cabeceras_firmadas_del_bff_son_las_de_antes(ctx)
    goldens.test_una_peticion_al_tsp_es_la_de_antes(ctx)
    goldens.test_una_orden_es_la_de_antes(ctx)


@pytest.mark.freeze_time(FROZEN)
def test_un_contexto_de_omoda_jaecoo_lleva_sus_constantes() -> None:
    marca = brands.OMODA_JAECOO
    ctx = _ctx(marca)
    ctx.dept_id = "31"        # el prefijo del país de la cuenta: la marca no tiene uno propio
    h = ebro_auth.headers_post("/tsp/v1/app/vmc/queryList", ctx=ctx)
    assert (h["TENANT-ID"], h["channelId"], h["version"], h["DEPT-ID"]) == ("300006", "1", "1.2.4", "31")
    firma, _ = ebro_auth.sign_post("/tsp/v1/app/vmc/queryList", int(h["timestamp"]),
                                   marca.bff_sign_secret, marca.bff_sign_nonce)
    assert h["signature"] == firma

    with patch.object(http.requests, "post") as post:
        post.return_value.json.return_value = {}
        http.signed_post(ctx, "UT", "/asr/manager/realtime", {"vin": ctx.vin})
    cuerpo = json.loads(post.call_args[1]["data"])
    assert post.call_args[0][0].startswith(marca.tsp_host)
    assert cuerpo["appId"] == "eu-1"
    assert cuerpo == tsp_sign.sign_body({"vin": ctx.vin}, int(post.call_args[1]["headers"]["timestamp"]),
                                        half=marca.tsp_sign_half, app_id="eu-1")


def test_una_cuenta_chery_necesita_su_canal_y_su_pais() -> None:
    with pytest.raises(brands.BrandIncomplete):
        brands.CHERY.ctx_fields()
    campos = brands.CHERY.ctx_fields(env={"channel_id": "5", "country_id": "7"})
    assert (campos["channel_id"], campos["country_id"]) == ("5", "7")
    assert brands.CHERY.needs_default_env and not brands.EBRO.needs_default_env


def test_el_env_de_una_cuenta_nunca_pisa_el_registro_de_la_marca() -> None:
    campos = brands.EBRO.ctx_fields(env={"channel_id": "9", "country_id": "9"})
    assert (campos["channel_id"], campos["country_id"]) == ("4", "1")


def test_todas_las_marcas_usan_el_cliente_oauth_que_manda_el_core() -> None:
    for marca in brands.BRANDS.values():
        assert "Basic " + base64.b64encode(marca.oauth_client.encode()).decode() == ebro_login.CLIENT_BASIC


def test_solo_ebro_esta_verificada() -> None:
    assert [m.key for m in brands.BRANDS.values() if m.verified] == ["ebro"]
    assert all(m.can_sign_in() for m in brands.BRANDS.values())


def test_el_secreto_de_pruebas_es_el_de_ebro_y_nadie_firma_con_el() -> None:
    """Hasta el 12-2026 tenía el secreto de pruebas de la app de Omoda/Jaecoo."""
    assert ebro_auth.SIGN_SECRET_TEST == "mY3wD9fC7qG2hD9fR1pX4pG0sJ5aE4kU"
    secretos = {m.bff_sign_secret for m in brands.BRANDS.values()} | {
        m.marketing_sign_secret for m in brands.BRANDS.values()}
    assert ebro_auth.SIGN_SECRET_TEST not in secretos


@pytest.mark.parametrize(
    ("tipo", "identificador", "usuario", "login_type"),
    [("phone", "600000000", "31_600000000", "mobile"), ("email", "a@b.nl", "a@b.nl", "email")],
)
def test_el_login_de_cuerpo_lo_manda_todo_en_el_formulario(tipo, identificador, usuario, login_type) -> None:
    marca = brands.OMODA_JAECOO
    with patch.object(ebro_login.requests, "post") as post:
        post.return_value.status_code = 200
        post.return_value.json.return_value = {"access_token": "AT", "refresh_token": "RT"}
        ok, _tok = ebro_login.form_password_login(
            identificador, "pw", "31", login_type=tipo, host=marca.bff_host,
            tenant_code=marca.login_tenant_code, app_version=marca.app_version)
    assert ok is True
    args, kwargs = post.call_args
    assert args[0] == marca.bff_host + ebro_login.OAUTH_PATH and kwargs["params"] == {}
    cuerpo = kwargs["data"]
    assert (cuerpo["username"], cuerpo["loginType"], cuerpo["grant_type"]) == (usuario, login_type, "password")
    assert cuerpo["password"] == ebro_login.aes_encrypt_password("pw")
    assert (kwargs["headers"]["tenant-code"], kwargs["headers"]["version"]) == ("300006", "1.2.4")
    assert "signature" not in kwargs["headers"]


def test_un_tipo_de_login_desconocido_se_rechaza() -> None:
    with pytest.raises(ValueError):
        ebro_login.form_password_login("x", "pw", "31", login_type="fax", host="h",
                                       tenant_code="t", app_version="v")


@pytest.mark.freeze_time(FROZEN)
def test_lepas_sigue_a_su_app_y_toma_de_chery_el_lado_empaquetado() -> None:
    """La app de Lepas 1.0.4 es la misma compilación que la de Chery 1.1.0: de su `.env.prod` salen
    el BFF, el tenant y el cliente OAuth; el lado TSP/MQTT y los secretos son los de Chery."""
    lepas, chery = brands.LEPAS, brands.CHERY
    assert (lepas.bff_host, lepas.login_tenant_code, lepas.app_version) == (
        "https://eu-lepas.cheryinternational.com/api", "3000011", "1.0.4")
    for campo in ("tsp_host", "mqtt_host", "mqtt_port", "tsp_tenant_id", "tsp_app_id", "tsp_app_secret",
                  "bff_sign_secret", "bff_sign_nonce", "marketing_sign_secret", "marketing_nonce",
                  "oauth_client", "login_form", "login_types", "pin_length", "reset_flow"):
        assert getattr(lepas, campo) == getattr(chery, campo), campo
    assert lepas.missing() == ["channel_id", "country_id", "dept_id"]
    assert lepas.needs_default_env and not lepas.verified

    ctx = _ctx(lepas, channel_id="5", country_id="7")
    h = ebro_auth.headers_post("/tsp/v1/app/vmc/queryList", ctx=ctx)
    assert (h["TENANT-ID"], h["channelId"], h["version"]) == ("3000011", "5", "1.0.4")
    firma, _ = ebro_auth.sign_post("/tsp/v1/app/vmc/queryList", int(h["timestamp"]),
                                   lepas.bff_sign_secret, lepas.bff_sign_nonce)
    assert h["signature"] == firma


def test_cada_marca_restablece_con_su_flujo() -> None:
    assert {m.key: m.reset_flow for m in brands.BRANDS.values()} == {
        "ebro": "v2", "omoda_jaecoo": "v3", "chery": "v3", "lepas": "v3"}
