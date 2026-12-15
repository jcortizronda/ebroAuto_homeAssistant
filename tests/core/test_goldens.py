"""Goldens: lo que se manda a la nube de Ebro, byte a byte, fijado ANTES del traspaso de EVbro.

Calculados con el código de `main` (0912d19), antes de portar las correcciones de protocolo, las
cuentas y las marcas. Esos cambios tocan la firma, las cabeceras y el login; para Ebro no deben
cambiar ni un byte. Si uno de estos tests falla, lo que ha cambiado es la petición real que sale
hacia el coche o hacia la cuenta del usuario: no se actualiza el valor sin entender por qué.

Se compara la huella SHA-256 de la petición completa (URL, cuerpo y cabeceras) para no copiar aquí
cabeceras enteras; `sign_body` va en claro porque es corto y es el centro de todo.
"""

from __future__ import annotations

import hashlib
import json
from unittest.mock import MagicMock, patch

import pytest

from custom_components.ebro.core import commands, ebro_auth, ebro_login, http, tsp_sign
from custom_components.ebro.core.context import CoreCtx

FROZEN = "2026-01-15 12:00:00+00:00"


def _huella(valor) -> str:
    return hashlib.sha256(
        json.dumps(valor, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


@pytest.fixture
def ctx() -> CoreCtx:
    return CoreCtx(
        vin="LXXXXXXXXXXXXXXXX",
        tuserid="tu",
        pin="123456",
        token_path="/nonexistent/t.json",
        taskid_file="/dev/null",
    )


def test_el_cuerpo_tsp_se_firma_como_antes() -> None:
    assert tsp_sign.sign_body({"vin": "LXXXXXXXXXXXXXXXX", "x": "1"}, 1768478400000) == {
        "vin": "LXXXXXXXXXXXXXXXX",
        "x": "1",
        "appId": "euebro-1",
        "sign": "UHVKC8DZYN3YV/WW5OXPDM3FTT171P0PI9YESOVHWN4=",
    }


@pytest.mark.freeze_time(FROZEN)
def test_las_cabeceras_firmadas_del_bff_son_las_de_antes(ctx: CoreCtx) -> None:
    esperado = "fe0d06e1bb8565618a60f346d11e7a414ec82af6c9edb70d004f5f919ed19f2f"
    assert _huella(ebro_auth.headers_post("/tsp/v1/app/vmc/queryList", ctx=ctx)) == esperado
    assert _huella(ebro_auth.headers_post("/tsp/v1/app/vmc/queryList")) == esperado


@pytest.mark.freeze_time(FROZEN)
def test_una_peticion_al_tsp_es_la_de_antes(ctx: CoreCtx) -> None:
    with patch.object(http.requests, "post") as post:
        post.return_value.json.return_value = {}
        http.signed_post(ctx, "UT", "/asr/manager/realtime", {"vin": ctx.vin})
    args, kwargs = post.call_args
    assert _huella({"url": args[0], "data": kwargs["data"], "headers": kwargs["headers"]}) == (
        "981bc629ee34e3bd7dc686d839e8dbfa5f08eb43f0b02ee30af85740d1ebf5f3"
    )


@pytest.mark.freeze_time(FROZEN)
def test_el_login_y_la_renovacion_son_los_de_antes() -> None:
    with patch.object(ebro_login.requests, "post") as post:
        post.return_value.json.return_value = {}
        post.return_value.status_code = 401
        ebro_login.password_login("600000000", "pw")
        args, kwargs = post.call_args
        assert _huella({"url": args[0], **kwargs}) == (
            "a76555b99e08e741dee2c53146184b961cba5c894b5e703d80a558807952132d"
        )
        ebro_login.refresh_token("RT1")
        args, kwargs = post.call_args
        assert _huella({"url": args[0], **kwargs}) == (
            "ea7e264d18ea95ff891ac205790ddd34b0b685476cec87f0cb10bc154f0ab1b2"
        )


@pytest.mark.freeze_time(FROZEN)
def test_una_orden_es_la_de_antes(ctx: CoreCtx) -> None:
    capturado = {}

    def _urlopen(req, timeout):
        capturado.update(
            url=req.full_url, data=req.data.decode(), headers=dict(req.header_items())
        )
        resp = MagicMock()
        resp.read.return_value = b'{"code":"A00079"}'
        resp.status = 200
        cm = MagicMock()
        cm.__enter__.return_value = resp
        return cm

    with (
        patch.object(commands.wake, "_bff_login", return_value=("UT", "tu")),
        patch.object(commands, "get_taskid", return_value=("T", "cache")),
        patch("urllib.request.urlopen", side_effect=_urlopen),
    ):
        commands.send(ctx, "bloquear")
    assert _huella(capturado) == (
        "b1cc57a79f1b0b05989047cfb64b12d0d2594d37bcd938be863af6f33dc59c5e"
    )
