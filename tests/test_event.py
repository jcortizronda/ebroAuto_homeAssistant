"""Tests de la plataforma `event`: «Avisos del coche», leídos del centro de mensajes de la nube."""

from __future__ import annotations

from datetime import datetime, timedelta
from unittest.mock import MagicMock

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, snapshot_platform
from syrupy.assertion import SnapshotAssertion

from .conftest import get_coordinator
from .const import FROZEN_TIME, TEST_VIN

pytestmark = pytest.mark.freeze_time(FROZEN_TIME)

ENTITY_ID = "event.ebro_0001_avisos_del_coche"
ALARMA = "Recordatorio de alarma antirrobo"


@pytest.fixture
def platforms() -> list[str]:
    return [Platform.EVENT]


def _mensaje(id_: int, hace: timedelta, title: str = ALARMA, content: str = "") -> dict:
    enviado = dt_util.utcnow() - hace
    return {"id": id_, "title": title, "content": content or f"Alarma antirrobo de {TEST_VIN[:4]}***{TEST_VIN[-4:]} activada.",
            "sendTime": str(int(enviado.timestamp() * 1000)), "mobile": "600000000"}


async def _leer(hass: HomeAssistant, mock_core: dict[str, MagicMock], registros: list[dict]) -> None:
    coordinator = get_coordinator(hass)
    coordinator._car_messages_read_at = None
    mock_core["fetch_car_messages"].return_value = registros
    await coordinator.async_check_car_messages()
    await hass.async_block_till_done()


@pytest.mark.usefixtures("init_integration")
async def test_entities(
    hass: HomeAssistant,
    snapshot: SnapshotAssertion,
    entity_registry: er.EntityRegistry,
    mock_config_entry: MockConfigEntry,
) -> None:
    await snapshot_platform(hass, entity_registry, snapshot, mock_config_entry.entry_id)


@pytest.mark.usefixtures("init_integration")
async def test_un_aviso_nuevo_dispara_el_evento(hass: HomeAssistant, mock_core: dict[str, MagicMock]) -> None:
    await _leer(hass, mock_core, [_mensaje(1, timedelta(minutes=3))])

    estado = hass.states.get(ENTITY_ID)
    assert estado.attributes["event_type"] == "anti_theft"
    assert estado.attributes["title"] == ALARMA
    assert "mobile" not in estado.attributes


@pytest.mark.parametrize(
    ("hace", "otros"),
    [
        pytest.param(timedelta(hours=7), {}, id="mas-de-6-horas"),
        pytest.param(timedelta(minutes=3), {"title": "Carga programada", "content": "Cargador no conectado"},
                     id="no-es-un-aviso"),
        pytest.param(timedelta(minutes=3), {"content": "Alarma antirrobo de LYYY***9999 activada."},
                     id="otro-coche"),
    ],
)
@pytest.mark.usefixtures("init_integration")
async def test_lo_que_no_se_publica(
    hass: HomeAssistant, mock_core: dict[str, MagicMock], hace: timedelta, otros: dict[str, str]
) -> None:
    await _leer(hass, mock_core, [_mensaje(1, hace, **otros)])

    assert hass.states.get(ENTITY_ID).state == "unknown"


@pytest.mark.usefixtures("init_integration")
async def test_un_aviso_se_publica_una_sola_vez(hass: HomeAssistant, mock_core: dict[str, MagicMock]) -> None:
    await _leer(hass, mock_core, [_mensaje(1, timedelta(minutes=3))])
    primero = hass.states.get(ENTITY_ID).state

    await _leer(hass, mock_core, [_mensaje(1, timedelta(minutes=3))])

    assert hass.states.get(ENTITY_ID).state == primero


@pytest.mark.usefixtures("init_integration")
async def test_el_buzon_se_lee_como_mucho_cada_5_minutos(
    hass: HomeAssistant, mock_core: dict[str, MagicMock]
) -> None:
    coordinator = get_coordinator(hass)
    coordinator._car_messages_read_at = None
    mock_core["fetch_car_messages"].reset_mock()

    await coordinator.async_check_car_messages()
    await coordinator.async_check_car_messages()

    assert mock_core["fetch_car_messages"].call_count == 1


@pytest.mark.usefixtures("init_integration")
async def test_lo_anterior_al_ultimo_aviso_no_se_repite_tras_reiniciar(
    hass: HomeAssistant, mock_core: dict[str, MagicMock]
) -> None:
    coordinator = get_coordinator(hass)
    coordinator.car_messages_since = dt_util.utcnow() - timedelta(minutes=1)

    await _leer(hass, mock_core, [_mensaje(1, timedelta(minutes=3))])

    assert hass.states.get(ENTITY_ID).state == "unknown"
    assert isinstance(coordinator.car_messages_since, datetime)
