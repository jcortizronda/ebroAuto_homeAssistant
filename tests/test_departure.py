"""Tests de `vehicle/departure.py` — la salida programada: leerla y construir lo que se envía.

Puros: la hora local se fija con la zona horaria de HA (como en los tests de la carga
programada), y `travelTime` viaja en UTC.
"""

from __future__ import annotations

import pytest

from custom_components.ebro.vehicle.departure import (
    DepartureSchedule,
    build_departure,
    parse_departure,
)


@pytest.mark.freeze_time("2026-01-15 12:00:00+00:00")
async def test_build_departure_pasa_la_hora_a_utc(hass) -> None:
    await hass.config.async_set_time_zone("Europe/Madrid")
    assert build_departure(8 * 60, True) == {
        "mainSwitcher": 1,
        "appointmentTravelAOS": [
            {"switcher": 1, "travelTime": 420, "travelWeekday": [1, 2, 3, 4, 5, 6, 7]}
        ],
    }
    assert build_departure(8 * 60, True, (1, 2, 3, 4, 5))["appointmentTravelAOS"][0][
        "travelWeekday"] == [1, 2, 3, 4, 5]
    apagada = build_departure(8 * 60, False)
    assert apagada["mainSwitcher"] == 0 and apagada["appointmentTravelAOS"][0]["switcher"] == 0


@pytest.mark.freeze_time("2026-01-15 12:00:00+00:00")
async def test_parse_departure_lee_la_primera_salida_en_hora_local(hass) -> None:
    await hass.config.async_set_time_zone("Europe/Madrid")
    payload = {
        "mainSwitcher": 1,
        "appointmentTravelSetVOS": [
            {"switcher": 1, "travelTime": 420, "travelDate": [1, 2, 3, 4, 5, 6, 7]},
            {"switcher": 0, "travelTime": 600, "travelDate": [6]},
        ],
    }
    assert parse_departure(payload) == DepartureSchedule(
        enabled=True, start_minutes=8 * 60, days=(1, 2, 3, 4, 5, 6, 7)
    )


@pytest.mark.parametrize(
    ("main", "propio"),
    [(0, 1), (1, 0), (0, 0)],
)
def test_una_salida_solo_cuenta_con_los_dos_interruptores(main, propio) -> None:
    """Se vio un coche con una salida activa y `mainSwitcher = 0`: no sale."""
    payload = {"mainSwitcher": main,
               "appointmentTravelSetVOS": [{"switcher": propio, "travelTime": 420}]}
    assert parse_departure(payload).enabled is False


@pytest.mark.parametrize("payload", [None, {}, {"code": "1"}, "texto"])
def test_una_respuesta_sin_salida_no_es_interpretable(payload) -> None:
    assert parse_departure(payload) is None


def test_sin_salidas_en_la_lista_queda_apagada_y_sin_hora() -> None:
    assert parse_departure({"mainSwitcher": 1, "appointmentTravelSetVOS": []}) == DepartureSchedule(
        enabled=False, start_minutes=None, days=()
    )
