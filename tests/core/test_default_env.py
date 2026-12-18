"""Tests de `core/default_env.py` — el canal y el país de cada cuenta Chery (`defaultEnv`).

No probado contra ninguna nube (según EVbro). Ninguna prueba sale a internet: la red está
bloqueada en todas (pytest-socket, vía el plugin de Home Assistant).
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
import requests

from custom_components.ebro.core import brands, default_env, ebro_auth


def _fetch():
    marca = brands.CHERY
    return default_env.fetch(marca.bff_host, tenant_code=marca.login_tenant_code,
                             app_version=marca.app_version, sign_secret=marca.bff_sign_secret,
                             sign_nonce=marca.bff_sign_nonce, dept_id="48")


def test_la_peticion_es_el_get_firmado_sin_parametros() -> None:
    resp = MagicMock()
    resp.json.return_value = {"code": 0, "data": {"channelId": "5", "country": "12", "tspEnv": "0"}}
    with patch.object(default_env.requests, "get", return_value=resp) as get:
        assert _fetch() == {"channel_id": "5", "country_id": "12", "tsp_env": "0"}

    args, kwargs = get.call_args
    assert args[0] == brands.CHERY.bff_host + "/tsp/v1/app/env/defaultEnv"
    h = kwargs["headers"]
    assert h["url"] == "/v1/app/env/defaultEnv" and "keys" not in h and "params" not in kwargs
    assert h["signature"] == ebro_auth.sign_post(
        "/v1/app/env/defaultEnv", int(h["timestamp"]), brands.CHERY.bff_sign_secret,
        brands.CHERY.bff_sign_nonce)[0]
    assert h["DEPT-ID"] == "48" and h["TENANT-ID"] == brands.CHERY.login_tenant_code


@pytest.mark.parametrize(
    "respuesta",
    [
        {"code": 0, "data": {"channelId": "5"}},
        {"code": 0, "data": {"channelId": "x", "country": "1"}},
        {"code": 0, "data": {"channelId": "12345", "country": "1"}},
        {"code": 1, "data": None},
        [],
    ],
)
def test_sin_canal_y_pais_validos_se_rechaza(respuesta) -> None:
    with pytest.raises(default_env.DefaultEnvError):
        default_env.parse(respuesta)


def test_red_o_respuesta_no_json_son_default_env_error() -> None:
    with (
        patch.object(default_env.requests, "get", side_effect=requests.ConnectionError("x")),
        pytest.raises(default_env.DefaultEnvError),
    ):
        _fetch()
    resp = MagicMock(status_code=502)
    resp.json.side_effect = ValueError("no es JSON")
    with patch.object(default_env.requests, "get", return_value=resp), pytest.raises(default_env.DefaultEnvError):
        _fetch()


def test_default_env_error_no_es_runtime_error() -> None:
    assert not issubclass(default_env.DefaultEnvError, RuntimeError)
