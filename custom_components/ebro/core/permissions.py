#!/usr/bin/env python3
"""What the brand's cloud lets this account do with this car: `queryVehicleAuthority` read as a set of DENIED ids.

The official app asks `/tsp/v1/app/vmc/queryVehicleAuthority` (`{vin, channelId, tUserId}`) for `data.permissionList`, a list
of ~330 entries `{id, name, state, parentId, isChild, child}` per ACCOUNT and car; `state` 1 lets the function be used, 0 does
not. Each control of its interface asks `RusPermissionsProvider::isShowByPermission(id)` before it is shown, and the quick
heating order (`heatingControl`) carries only the parts whose permission is granted (`controlOneTouchHeatOrCool`). An S700 PHEV
answers A00084 to the whole quick heating order EVbro used to send (every key of the S900's), which the official app sends
without the keys that car lacks.

Three pure pieces, no state and no database, so the Home Assistant integration can copy this module as it is:

* `parse_denied` / `query_denied`: the response read as a frozenset of denied ids (state 0). **Fail open**: an id that is not
  in the list is unknown and counts as allowed, and a response that cannot be read is `None` (unknown: nothing changes). The
  official app hides a missing id; EVbro does not, because hiding a working control on a guess would be worse than today.
* `unsupported(key, denied)`: whether a catalogue command needs a permission the cloud KNOWS is denied.
* `prune_for_permissions(key, body, denied)`: the body without the keys whose permission is denied, as the app builds it.
"""
from __future__ import annotations

from . import vehicles

QUERY_PATH = vehicles.AUTHORITY_PATHS[0]          # /tsp/v1/app/vmc/queryVehicleAuthority

#: Quick heating (`heatingControl`): each optional key of the body and the permission that lets it travel. `temperature`,
#: `duration`, `airControlType` and `airType` always go (`CVOneTouchHeatParam::toJson`; the app leaves the others null).
QUICK_HEAT_FIELDS = {
    "steerWheelHeatSwitch": 2094,
    "frontWindshieldHeat": 2095,
    "mSeatHeating": 2096,
    "pSeatHeating": 2097,
    "blSeatHeating": 2098,
    "brSeatHeating": 2099,
}

#: Commands whose body is built per car: command key → {body key: permission id}.
PRUNABLE = {
    "calefaccion_rapida": QUICK_HEAT_FIELDS,
    "calefaccion_rapida_off": QUICK_HEAT_FIELDS,
}

#: What each catalogue command needs. A tuple of REQUIREMENTS; each requirement is a tuple of ids of which ANY may grant it
#: (the app shows a seat's heat button when either its climate sub-permission or its seat sub-permission is granted). A command
#: is unsupported when some requirement has EVERY one of its ids known denied. Commands not listed are never refused here.
_SEAT_GATES = {
    # seat: (heat ids, ventilation ids) — airControl sub-permission | seatControl sub-permission
    "conductor": ((2047, 2141), (2049, 2143)),
    "pasajero": ((2048, 2142), (20410, 2144)),
    "tras_izq": ((20412, 2145), (20414, 2147)),
    "tras_der": ((20413, 2146), (20415, 2148)),
}
_GATES = {
    "clima": ((204,),),
    "purificador": ((204,), (2046,)),
    "desempanar": ((204,), (2045,)),
    "defrost_parabrisas": ((215, 20416),),       # its own order (215) or as part of the climate one (20416)
    "defrost_luneta": ((232, 20411),),           # its own order (232, not checked by the app) or in the climate one (20411)
    "volante_caliente": ((208,),),
    "calefaccion_rapida": ((209,),),
    "bloquear": ((203,),),
    "desbloquear": ((203,),),
    "maletero": ((205,),),
    "ventanillas_abrir": ((206,), (2061,)),
    "ventanillas_cerrar": ((206,),),
    "ventilar_ventanillas": ((206,), (2062,)),
    "techo_abrir": ((207,), (2071,)),
    "techo_cerrar": ((207,),),
    "techo_ventilar": ((207,), (2072,)),
    "carga_prog": ((213,),),
    "salida_prog": ((212,),),
    "encontrar_coche_luces": ((202,),),
    "alarma": ((401,),),
    **{f"asiento_{seat}_caliente": (heat,) for seat, (heat, _vent) in _SEAT_GATES.items()},
    **{f"asiento_{seat}_ventilacion": (vent,) for seat, (_heat, vent) in _SEAT_GATES.items()},
}


def _gate_name(key: str) -> str:
    """The `_GATES` entry of a command key: the ON and OFF orders of one function share it (`clima_on`/`clima_off`,
    `asiento_conductor_caliente_off`, `maletero_abrir`…)."""
    if key in _GATES:
        return key
    for suffix in ("_off", "_on", "_abrir", "_cerrar"):
        if key.endswith(suffix) and key[: -len(suffix)] in _GATES:
            return key[: -len(suffix)]
    return key


def requirements(key: str) -> tuple:
    """The permission requirements of a catalogue command (see `_GATES`); empty when nothing gates it."""
    return _GATES.get(_gate_name(key), ())


def _as_id(value) -> int | None:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def parse_denied(response) -> frozenset[int] | None:
    """The denied ids (`state` 0) of a `queryVehicleAuthority` response, or `None` when it cannot be read (an error code, no
    `data`, no list). Entries without a numeric id or with any state other than 0 are skipped; nested `child` lists are read too.
    Measured shape: `{"code": 0, "data": {"permissionList": [{"id": "2094", "state": 0, …}]}}` (ids as text)."""
    if not isinstance(response, dict) or str(response.get("code")) not in ("0", "200", "000000"):
        return None
    data = response.get("data")
    entries = data.get("permissionList") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        return None
    denied: set[int] = set()
    stack = list(entries)
    while stack:
        entry = stack.pop()
        if not isinstance(entry, dict):
            continue
        if isinstance(entry.get("child"), list):
            stack.extend(entry["child"])
        ident = _as_id(entry.get("id"))
        if ident is not None and _as_id(entry.get("state")) == 0:
            denied.add(ident)
    return frozenset(denied)


def query_denied(ctx) -> frozenset[int] | None:
    """Ask the cloud (the BFF: it does not wake the car) and return the denied ids, or `None` when the answer cannot be read.
    Network errors propagate: the caller decides how to log them."""
    return parse_denied(vehicles.claim_authority(ctx))


def _known(denied) -> frozenset[int]:
    if not denied:
        return frozenset()
    out = set()
    for value in denied:
        ident = _as_id(value)
        if ident is not None:
            out.add(ident)
    return frozenset(out)


def unsupported(key: str, denied) -> bool:
    """Whether the cloud KNOWS this car cannot do this command: some requirement has every one of its ids denied. With no list
    (`None`, empty) nothing is unsupported."""
    known = _known(denied)
    if not known:
        return False
    return any(all(ident in known for ident in requirement) for requirement in requirements(key))


def unsupported_commands(keys, denied) -> list[str]:
    """The keys of `keys` that `unsupported` refuses, sorted."""
    known = _known(denied)
    if not known:
        return []
    return sorted(k for k in keys if unsupported(k, known))


def prune_for_permissions(key: str, body: dict, denied) -> dict:
    """A copy of `body` without the keys whose permission is denied (only for the commands in `PRUNABLE`). Unknown permissions
    keep the key: with no list the body is the catalogue's, as before."""
    fields = PRUNABLE.get(key)
    known = _known(denied)
    if not fields or not known:
        return dict(body)
    return {k: v for k, v in body.items() if fields.get(k) not in known}
