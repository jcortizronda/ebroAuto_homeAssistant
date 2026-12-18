"""Salida programada («Reserva tu viaje» en la app oficial): leerla y construir lo que se envía.

Con la salida programada el coche prepara la batería para la hora de salida (texto de la app:
«El aislamiento de la batería comienza 1 hora y 30 minutos antes de su salida»). Si la batería
llega a calentarse de verdad no está comprobado: `queryBatteryPackHeat` respondió sin datos,
aunque el centro de mensajes de la nube sí tiene avisos «La batería se ha calentado para la hora
de salida» (datos de EVbro, 12-2026).

Hechos del protocolo (captura de la app oficial del 2026-11-21 y envíos desde EVbro):

* `travelTime` son MINUTOS DEL DÍA EN UTC, como la carga programada (la app pasa las dos por la
  misma función de zona horaria). Contrastado el 22-11-2026: la app enseñaba las 8:00 peninsulares
  (UTC+1) en una salida que viajó como 420.
* Al ESCRIBIR los días van en `travelWeekday`; al LEER (`travelQuery`), en `travelDate`.
  1 = lunes … 7 = domingo [DUDA: deducido del selector de días de la app, sin contrastar con un
  coche con un solo día elegido]. Una salida tan cerca de medianoche que su hora UTC cae en otro
  día viaja con los días tal como se eligieron: no se sabe si el coche los lee en hora local o en
  UTC. Aquí los días no se eligen: se devuelven los que tenía el coche, sin tocarlos.
* La lectura es una LISTA (un S800 tenía dos salidas). Una salida solo cuenta si están encendidos
  el interruptor general (`mainSwitcher`) y el suyo (`switcher`). Como la app, se enseña la
  primera y al guardar se envía solo esa; qué hace la nube con las demás no se ha observado.
* Programar no pide el coche apagado: en 745 órdenes de programación aceptadas (carga y salida)
  no hubo ningún rechazo del coche, tampoco con el coche en marcha (datos de EVbro).
* Cambio de hora: el coche guarda UTC, así que una salida a las 08:00 pasa a ser a las 09:00 con
  el horario de verano hasta que se vuelva a aplicar. Igual que la carga programada.
"""
from __future__ import annotations

from dataclasses import dataclass

from .charging import ALL_WEEKDAYS, _as_int, local_minutes_to_utc, utc_minutes_to_local


@dataclass(frozen=True)
class DepartureSchedule:
    """La salida programada TAL COMO LA TIENE EL COCHE (la primera de su lista)."""

    enabled: bool
    start_minutes: int | None      # reloj de pared local
    days: tuple[int, ...] = ()


def parse_departure(payload: dict | None) -> DepartureSchedule | None:
    """Respuesta de `travelQuery` → `DepartureSchedule`, o `None` si no es interpretable."""
    if not isinstance(payload, dict) or "mainSwitcher" not in payload:
        return None
    salidas = payload.get("appointmentTravelSetVOS")
    salida = (salidas[0] if isinstance(salidas, list) and salidas and isinstance(salidas[0], dict)
              else {})
    encendida = _as_int(payload.get("mainSwitcher")) == 1 and _as_int(salida.get("switcher")) == 1
    hora = _as_int(salida.get("travelTime"))
    dias = salida.get("travelDate")
    return DepartureSchedule(
        enabled=encendida,
        start_minutes=None if hora is None else utc_minutes_to_local(hora),
        days=tuple(int(d) for d in dias) if isinstance(dias, list) else (),
    )


def build_departure(start_minutes: int, enabled: bool, days: tuple[int, ...] = ()) -> dict:
    """Los `params` de `salida_prog_on`/`salida_prog_off`: el interruptor general y una salida,
    con la hora pasada a UTC. `days` = los días que tiene el coche; sin ninguno, todos."""
    estado = 1 if enabled else 0
    return {
        "mainSwitcher": estado,
        "appointmentTravelAOS": [{
            "switcher": estado,
            "travelTime": local_minutes_to_utc(int(start_minutes)),
            "travelWeekday": list(days or ALL_WEEKDAYS),
        }],
    }
