"""Tests de `core/permissions.py` — qué deja la nube hacer con este coche.

Copiados de los de EVbro (`tests/core/test_permissions.py`), donde nació el módulo. Lo central:
la calefacción rápida se recorta POR COCHE como la monta la app oficial (un S700 PHEV rechaza
el cuerpo completo con A00084), y sin lista de permisos no cambia nada (falla abierto).
"""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest

from custom_components.ebro.core import catalog, commands, permissions, taskid
from custom_components.ebro.core.context import CoreCtx

QUICK = catalog.CMD_MAP["calefaccion_rapida"]["body"]
S700_LIKE = {2094, 2098, 2099}          # sin volante calefactado ni asientos traseros


def _respuesta(*entradas, code=0) -> dict:
    return {"code": code, "data": {"permissionList": list(entradas)}}


def test_los_denegados_son_los_de_state_cero() -> None:
    respuesta = _respuesta(
        {"id": "2094", "state": 0}, {"id": "2095", "state": 1}, {"id": 209, "state": "0"}
    )
    assert permissions.parse_denied(respuesta) == frozenset({2094, 209})


def test_se_leen_tambien_los_hijos_y_se_saltan_las_entradas_raras() -> None:
    respuesta = _respuesta(
        {"id": "209", "state": 1, "child": [{"id": "2098", "state": 0}]},
        {"id": "sin-numero", "state": 0},
        {"state": 0},
        "no es un dict",
    )
    assert permissions.parse_denied(respuesta) == frozenset({2098})


@pytest.mark.parametrize(
    "respuesta",
    [
        None,
        [],
        "texto",
        {},
        {"code": 1, "data": None},
        {"code": 0, "data": None},
        {"code": 0, "data": {}},
        {"code": 0, "data": {"permissionList": "no es lista"}},
        {"code": 1, "data": {"permissionList": [{"id": "1", "state": 0}]}},
    ],
)
def test_una_respuesta_ilegible_es_desconocida(respuesta) -> None:
    assert permissions.parse_denied(respuesta) is None


def test_una_lista_vacia_es_conocida_y_no_deniega_nada() -> None:
    assert permissions.parse_denied(_respuesta()) == frozenset()
    assert permissions.unsupported_commands(catalog.CMD_MAP, frozenset()) == []


def test_query_denied_pregunta_queryvehicleauthority_con_el_coche_y_la_cuenta(tmp_path) -> None:
    ctx = CoreCtx(vin="LXXXXXXXXXXXXXXXX", tuserid="tu", token_path=str(tmp_path / "t.json"))
    resp = MagicMock()
    resp.json.return_value = _respuesta({"id": "208", "state": 0})

    with (
        patch.object(permissions.vehicles.wake, "_access_token", return_value="AT"),
        patch("requests.post", return_value=resp) as post,
    ):
        assert permissions.query_denied(ctx) == frozenset({208})

    url = post.call_args[0][0]
    assert url.endswith("/tsp/v1/app/vmc/queryVehicleAuthority")
    assert json.loads(post.call_args[1]["data"]) == {
        "vin": "LXXXXXXXXXXXXXXXX", "channelId": ctx.channel_id, "tUserId": "tu"
    }


def test_un_coche_como_el_s700_recibe_la_calefaccion_rapida_sin_lo_que_no_tiene() -> None:
    body = permissions.prune_for_permissions("calefaccion_rapida", QUICK, S700_LIKE)
    assert body == {
        "airControlType": "1", "airType": "1", "temperature": "30", "duration": "15",
        "mSeatHeating": "3", "pSeatHeating": "3", "frontWindshieldHeat": "1",
    }
    off = permissions.prune_for_permissions(
        "calefaccion_rapida_off", catalog.CMD_MAP["calefaccion_rapida_off"]["body"], S700_LIKE
    )
    assert not {"steerWheelHeatSwitch", "blSeatHeating", "brSeatHeating"} & set(off)
    assert off["airControlType"] == "0"


def test_sin_nada_relevante_denegado_el_cuerpo_es_el_del_catalogo() -> None:
    assert permissions.prune_for_permissions("calefaccion_rapida", QUICK, {401}) == QUICK
    assert permissions.prune_for_permissions("calefaccion_rapida", QUICK, None) == QUICK


def test_las_demas_ordenes_no_se_recortan_y_el_catalogo_no_cambia() -> None:
    antes = dict(QUICK)
    cuerpo = catalog.CMD_MAP["clima_on"]["body"]
    assert permissions.prune_for_permissions("clima_on", cuerpo, S700_LIKE | {204}) == cuerpo
    permissions.prune_for_permissions("calefaccion_rapida", QUICK, S700_LIKE)
    assert antes == QUICK


def test_los_ids_denegados_pueden_venir_como_texto() -> None:
    assert permissions.unsupported("volante_caliente", {"208"})
    assert "steerWheelHeatSwitch" not in permissions.prune_for_permissions(
        "calefaccion_rapida", QUICK, {"2094"}
    )


def test_permisos_desconocidos_no_rechazan_nada() -> None:
    assert permissions.unsupported_commands(catalog.CMD_MAP, None) == []
    assert not permissions.unsupported("techo_abrir", None)


def test_un_asiento_necesita_sus_dos_permisos_denegados() -> None:
    assert not permissions.unsupported("asiento_conductor_caliente", {2047})
    assert permissions.unsupported("asiento_conductor_caliente", {2047, 2141})
    assert permissions.unsupported("asiento_conductor_caliente_off", {2047, 2141})


def test_on_y_off_comparten_su_permiso() -> None:
    assert permissions.unsupported_commands(catalog.CMD_MAP, {208, 209}) == [
        "calefaccion_rapida", "calefaccion_rapida_off", "volante_caliente", "volante_caliente_off",
    ]


def test_un_subpermiso_o_su_padre_hacen_no_soportada_una_orden_de_ventanillas() -> None:
    assert permissions.unsupported("ventanillas_abrir", {2061})
    assert not permissions.unsupported("ventanillas_cerrar", {2061})
    assert permissions.unsupported("ventanillas_cerrar", {206})
    assert permissions.unsupported("techo_ventilar", {2072})


def test_cada_orden_con_permiso_existe_en_el_catalogo() -> None:
    for gate in permissions._GATES:
        assert any(k == gate or k.startswith(f"{gate}_") for k in catalog.CMD_MAP), gate


@pytest.mark.freeze_time("2026-01-15 12:00:00+00:00")
def test_send_lleva_solo_las_partes_que_tiene_el_coche(tmp_path) -> None:
    ctx = CoreCtx(vin="LXXXXXXXXXXXXXXXX", tuserid="tu", pin="123456",
                  token_path=str(tmp_path / "t.json"), taskid_file=str(tmp_path / "x"))
    taskid.remember_taskid(ctx, "tu", "T")
    resp = MagicMock()
    resp.read.return_value = b'{"code": "A00079"}'
    resp.status = 200
    cm = MagicMock()
    cm.__enter__.return_value = resp

    with (
        patch.object(commands.wake, "_bff_login", return_value=("UT", "tu")),
        patch("urllib.request.urlopen", return_value=cm) as urlopen,
    ):
        commands.send(ctx, "calefaccion_rapida", denied=S700_LIKE)

    enviado = json.loads(urlopen.call_args[0][0].data.decode())
    assert "steerWheelHeatSwitch" not in enviado and "blSeatHeating" not in enviado
    assert enviado["mSeatHeating"] == "3" and enviado["taskId"] == "T"
