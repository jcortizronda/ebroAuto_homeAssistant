"""Tests de `core/messages.py`: el buzón de mensajes del coche y los tres avisos que se leen en él.

Los textos son los vistos en la nube de Ebro el 15-12-2026 (traspaso de EVbro, D5 y F4), con el VIN
de ejemplo tapado como lo tapa la nube. Ninguno se ha provocado a propósito.
"""
from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import patch

import pytest

from custom_components.ebro.core import messages
from custom_components.ebro.core.context import CoreCtx

VIN = "LXXXXXXXXXXXX1234"


@pytest.mark.parametrize(
    ("title", "content", "tipo"),
    [
        pytest.param("Recordatorio de alarma antirrobo", "Alarma antirrobo de LXXX*********1234 activada. Compruébelo.",
                     messages.ANTI_THEFT, id="alarma"),
        pytest.param("Recordatorio de detección de seres vivos",
                     "Se han dejado <b>personas o animales</b> domésticos en el vehículo.", messages.OCCUPANT,
                     id="seres-vivos"),
        pytest.param("Alerta de estado anormal del vehículo",
                     "Nivel de batería bajo. Ponga en marcha el vehículo.", messages.LOW_12V, id="12v"),
        pytest.param("Alerta de estado anormal del vehículo",
                     "Nivel de combustible bajo. Nivel de batería bajo.", None, id="combustible-no"),
        pytest.param("Carga programada", "Cargador no conectado", None, id="otro"),
    ],
)
def test_clasifica_por_el_texto(title: str, content: str, tipo: str | None) -> None:
    assert messages.classify({"title": title, "content": content}) == tipo


def test_send_time_son_milisegundos_en_texto() -> None:
    assert messages.sent_at({"sendTime": "1797376800000"}) == datetime(2026, 12, 15, 23, 20, tzinfo=UTC)
    assert messages.sent_at({"sendTime": None}) is None
    assert messages.sent_at({"sendTime": "ayer"}) is None


@pytest.mark.parametrize(
    ("texto", "es_suyo"),
    [
        pytest.param("Alarma antirrobo de LXXX*********1234 activada.", True, id="este-coche"),
        pytest.param("Alarma antirrobo de LYYY*********9999 activada.", False, id="otro-coche"),
        pytest.param("Nivel de batería bajo.", True, id="sin-vin"),
    ],
)
def test_empareja_el_coche_por_el_vin_tapado(texto: str, es_suyo: bool) -> None:
    assert messages.is_for({"content": texto}, VIN) is es_suyo


def test_lee_el_buzon_sin_marcar_nada_como_leido(tmp_path) -> None:
    ctx = CoreCtx(vin=VIN, token_path=str(tmp_path / "t.json"), taskid_file=str(tmp_path / "x"))
    with (
        patch.object(messages.wake, "_access_token", return_value="AT"),
        patch.object(messages, "bff_post", return_value={"code": "0", "data": {"records": [{"id": 1}, "x"]}}) as post,
    ):
        registros = messages.fetch(ctx)

    assert registros == [{"id": 1}]
    ruta, cuerpo = post.call_args[0][1:3]
    assert ruta == "/message-center/v1/message/inbox/inboxs/C/pagingToC"
    assert cuerpo == {"messageTypeCode": "vehicleMessage", "isSetRead": False, "pageNo": 1, "pageSize": 20}
    assert post.call_args[1]["headers"]["Authorization"] == "Bearer AT"
