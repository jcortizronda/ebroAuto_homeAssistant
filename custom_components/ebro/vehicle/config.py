"""El config entry, ya parseado, y la única fábrica del `CoreCtx`.

El componente construye un `CoreCtx` en dos momentos muy distintos: durante el **alta**, cuando
todavía no hay entry y los datos vienen del formulario, y en **runtime**, desde el entry ya
guardado. Eran dos funciones separadas — `config_flow._ctx_del_flow` y
`coordinator._build_ctx` — que rellenaban los mismos doce campos leyendo las mismas claves
`CONF_*` con los mismos respaldos en `DEFAULTS`. Dos fábricas del mismo objeto que podían
divergir sin que nada lo notara: añadir un parámetro de región y olvidarse de una de las dos
significa que el alta funciona y el runtime no (o al revés), con un fallo que solo aparece en
producción.

Aquí hay un solo dataclass con dos constructores y una sola función que fabrica el `CoreCtx`.
Las RUTAS (token, taskId) siguen fuera a propósito: son lo único que de verdad cambia entre los
dos momentos — durante el alta el token va a un archivo «pendiente» que solo al final se mueve
a su nombre definitivo por VIN.
"""
from __future__ import annotations

from dataclasses import dataclass
import os
from typing import Any

from ..const import (
    CONF_AREA_CODE,
    CONF_BFF,
    CONF_BRAND,
    CONF_CAR_MQTT_HOST,
    CONF_CAR_MQTT_PORT,
    CONF_CERTS_SRC,
    CONF_CHANNEL_ID,
    CONF_COUNTRY_ID,
    CONF_EMAIL,
    CONF_PHONE,
    CONF_PIN,
    CONF_SIGN_KEY,
    CONF_TSP_HOST,
    CONF_TUSERID,
    CONF_VIN,
    DEFAULT_AREA_CODE,
    DEFAULTS,
)
from ..core import brands, tsp_sign

#: Carpeta de los fuentes de `core/`, que el contexto transporta para los subprocesos de login.
CORE_DIR = os.path.join(os.path.dirname(__file__), "core")

#: Generación automática del taskId. Sin ella los comandos no pueden partir (hacen falta un
#: taskId validado por checkPassword), así que solo se desactiva para diagnóstico. Se lee del
#: entorno UNA vez, aquí: antes estaba enterrada dentro de `coordinator._build_ctx`.
_MINT_TASKID_OFF = ("0", "", "false", "no")


def _mint_taskid_default() -> bool:
    return os.environ.get("EBRO_MINT_TASKID", "1") not in _MINT_TASKID_OFF


@dataclass(frozen=True)
class VehicleConfig:
    """Lo que el componente necesita saber de un vehículo para hablar con él.

    Es solo configuración: ni estado, ni conexiones, ni Home Assistant. El estado por vehículo
    (anti-bloqueo del PIN, caché del taskId, cooldowns) vive en `CoreCtx.state`, que nace con
    el contexto y debe sobrevivir a toda la vida del entry.
    """

    # — identidad de la cuenta y del coche —
    vin: str = ""
    tuserid: str = ""
    pin: str = ""
    email: str = ""
    sign_key: str = ""

    # — región: a qué servidores se habla —
    bff: str = DEFAULTS[CONF_BFF]
    tsp_host: str = DEFAULTS[CONF_TSP_HOST]
    channel_id: str = DEFAULTS[CONF_CHANNEL_ID]
    car_host: str = DEFAULTS[CONF_CAR_MQTT_HOST]
    car_port: int = DEFAULTS[CONF_CAR_MQTT_PORT]

    # — marca (core/brands.py): vacío o "ebro" = Ebro, como antes de las marcas —
    brand: str = brands.DEFAULT_BRAND
    country_id: str = ""      # el de la cuenta (Chery, desde `defaultEnv`); vacío = el de la marca
    area_code: str = DEFAULT_AREA_CODE   # prefijo del país: `DEPT-ID` de una marca sin uno propio

    # — comportamiento —
    certs_src: str = ""
    mint_taskid: bool = True

    @classmethod
    def from_entry(cls, entry) -> VehicleConfig:
        """Desde un config entry ya guardado (runtime)."""
        data = {**DEFAULTS, **dict(entry.data)}
        return cls(
            vin=data[CONF_VIN],
            tuserid=data[CONF_TUSERID],
            pin=data.get(CONF_PIN, ""),
            # El teléfono sustituyó al email como identificador de acceso (2026-07-27); las
            # entradas viejas siguen guardando `email`.
            email=data.get(CONF_EMAIL, "") or data.get(CONF_PHONE, ""),
            # La HALF de firma es una constante de la app (de la marca): el config flow ya no la
            # pide y solo se respeta el valor guardado si una entrada antigua lo trae.
            sign_key=data.get(CONF_SIGN_KEY, "") or _sign_half(data.get(CONF_BRAND)),
            bff=data[CONF_BFF],
            tsp_host=data[CONF_TSP_HOST],
            channel_id=str(data.get(CONF_CHANNEL_ID, DEFAULTS[CONF_CHANNEL_ID])),
            car_host=data[CONF_CAR_MQTT_HOST],
            car_port=int(data[CONF_CAR_MQTT_PORT]),
            certs_src=data.get(CONF_CERTS_SRC) or "",
            mint_taskid=_mint_taskid_default(),
            brand=data.get(CONF_BRAND) or brands.DEFAULT_BRAND,
            country_id=str(data.get(CONF_COUNTRY_ID) or ""),
            area_code=str(data.get(CONF_AREA_CODE) or DEFAULT_AREA_CODE).strip().lstrip("+"),
        )

    @classmethod
    def from_flow_data(cls, data: dict[str, Any]) -> VehicleConfig:
        """Desde los datos que el usuario acaba de teclear en el config flow (alta/reauth).

        Aquí puede faltar casi todo — el VIN no se conoce hasta después del login — así que se
        acepta lo que haya y el resto queda en los valores por defecto de región.
        """
        return cls(
            vin=data.get(CONF_VIN, ""),
            tuserid=data.get(CONF_TUSERID, ""),
            pin=data.get(CONF_PIN, ""),
            email=data.get(CONF_PHONE, ""),
            sign_key=_sign_half(data.get(CONF_BRAND)),
            bff=data.get(CONF_BFF, DEFAULTS[CONF_BFF]),
            tsp_host=data.get(CONF_TSP_HOST, DEFAULTS[CONF_TSP_HOST]),
            channel_id=str(data.get(CONF_CHANNEL_ID, DEFAULTS[CONF_CHANNEL_ID])),
            brand=data.get(CONF_BRAND) or brands.DEFAULT_BRAND,
            country_id=str(data.get(CONF_COUNTRY_ID) or ""),
            area_code=str(data.get(CONF_AREA_CODE) or DEFAULT_AREA_CODE).strip().lstrip("+"),
        )


def _sign_half(brand: str | None) -> str:
    """La HALF de la firma del TSP de la marca (la de Ebro sin marca)."""
    record = brands.get(brand)
    return tsp_sign.HALF if record.key == brands.DEFAULT_BRAND else (record.tsp_sign_half or "")


#: qué clave de la entrada corresponde a qué campo del registro de marca
_REGION_FROM_BRAND = {
    CONF_BFF: "bff_host",
    CONF_TSP_HOST: "tsp_host",
    CONF_CAR_MQTT_HOST: "mqtt_host",
    CONF_CAR_MQTT_PORT: "mqtt_port",
    CONF_CHANNEL_ID: "channel_id",
}


def apply_brand_defaults(data: dict[str, Any]) -> dict[str, Any]:
    """Los datos del alta con los servidores y el canal de la marca elegida.

    El formulario rellena los ajustes internos con los valores de Ebro (`DEFAULTS`). Con otra
    marca, cada uno que siga en el valor de Ebro (o falte) pasa al de la marca; uno que el
    usuario haya cambiado a mano se respeta. Un canal que la marca deja a cada cuenta (Chery) se
    quita: lo pone `defaultEnv` antes del login."""
    record = brands.get(data.get(CONF_BRAND))
    if record.key == brands.DEFAULT_BRAND:
        return dict(data)
    out = dict(data)
    for key, attr in _REGION_FROM_BRAND.items():
        if out.get(key) in (None, "", DEFAULTS[key]):
            value = getattr(record, attr)
            if value is None:
                out.pop(key, None)
            else:
                out[key] = value
    return out


# Región cuando el idioma de HA no la lleva («es» → «es-ES»); sin entrada aquí, la del propio
# idioma («it» → «it-IT»).
_LANGUAGE_REGION = {
    "ca": "ES", "cs": "CZ", "da": "DK", "el": "GR", "en": "GB", "eu": "ES", "gl": "ES",
    "nb": "NO", "sv": "SE", "uk": "UA", "zh-Hans": "CN", "zh-Hant": "TW",
}


def accept_language(language: str | None) -> str:
    """Idioma de Home Assistant (`hass.config.language`) → `Accept-Language` como la app
    («es» → «es-ES», «pt-BR» tal cual). Sin idioma, el de siempre."""
    from ..core.context import DEFAULT_ACCEPT_LANGUAGE

    if not language:
        return DEFAULT_ACCEPT_LANGUAGE
    idioma, _, region = language.partition("-")
    if len(region) == 2:
        return f"{idioma.lower()}-{region.upper()}"
    region = _LANGUAGE_REGION.get(language) or _LANGUAGE_REGION.get(idioma) or idioma.upper()
    return f"{idioma.lower()}-{region}"


def build_ctx(config: VehicleConfig, *, token_path: str, taskid_file: str = "",
              language: str | None = None):
    """El ÚNICO sitio donde se construye un `CoreCtx`.

    Las rutas van aparte porque son lo único que difiere entre el alta y el runtime: durante el
    alta el token se escribe en un archivo «pendiente» compartido, que solo al crear la entrada
    se mueve a su nombre definitivo por VIN.
    """
    from ..core.context import CoreCtx

    campos: dict[str, Any] = {
        "vin": config.vin,
        "tuserid": config.tuserid,
        "pin": config.pin,
        "email": config.email,
        "sign_key": config.sign_key,
        "token_path": token_path,
        "taskid_file": taskid_file,
        "src_dir": CORE_DIR,
        "tsp_host": config.tsp_host,
        "bff": config.bff,
        "channel_id": config.channel_id,
        "mint_taskid": config.mint_taskid,
        "accept_language": accept_language(language),
    }
    # Ebro: exactamente el contexto de siempre (sus constantes son los valores por defecto de
    # core/). Otra marca: las constantes de su registro, con los servidores y el canal que tenga
    # la entrada (pueden haberse cambiado a mano) y el país que dio la nube.
    record = brands.get(config.brand)
    if record.key != brands.DEFAULT_BRAND:
        marca = record.ctx_fields(env={"channel_id": config.channel_id,
                                       "country_id": config.country_id})
        for propio in ("bff", "tsp_host", "channel_id"):
            marca.pop(propio)
        if not marca["dept_id"]:
            marca["dept_id"] = config.area_code
        if config.sign_key:
            marca.pop("sign_key")
        campos.update(marca)
    return CoreCtx(**campos)
