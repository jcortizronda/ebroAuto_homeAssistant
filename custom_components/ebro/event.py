"""Evento «Avisos del coche»: los avisos que el coche deja en el centro de mensajes de la nube.

Alarma antirrobo, personas o animales dentro y batería de 12 V baja (ver `core/messages.py`). Se
leen tras cada lectura del coche, como mucho cada 5 minutos: con «Actualización automática»
apagada no llega ninguno. Ninguno se ha comprobado provocándolo a propósito.
"""
from __future__ import annotations

from homeassistant.components.event import ENTITY_ID_FORMAT, EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .core.messages import EVENT_TYPES
from .entity import EbroEntity
from .models import EbroConfigEntry
from .vehicle.coordinator import car_message_signal


async def async_setup_entry(
    hass: HomeAssistant, entry: EbroConfigEntry, add: AddEntitiesCallback
) -> None:
    add([EbroCarMessages(entry.runtime_data)])


class EbroCarMessages(EbroEntity, EventEntity):
    _attr_icon = "mdi:message-alert"

    def __init__(self, coord) -> None:
        super().__init__(coord, "Ebro Avisos del coche", "car_messages",
                         entity_id_format=ENTITY_ID_FORMAT)
        self._attr_event_types = list(EVENT_TYPES)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        # Lo ya publicado antes de reiniciar no se vuelve a publicar
        last = await self.async_get_last_state()
        anterior = dt_util.parse_datetime(last.state) if last is not None else None
        if anterior is not None:
            self.coordinator.car_messages_since = anterior
        self.async_on_remove(async_dispatcher_connect(
            self.hass, car_message_signal(self.coordinator.entry.entry_id), self._on_message))

    @callback
    def _on_message(self, event_type: str, attributes: dict) -> None:
        self._trigger_event(event_type, attributes)
        self.async_write_ha_state()
