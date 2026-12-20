"""Tests de `config_flow.py` — alta, selección de vehículo, reconfiguración, reauth y opciones.

Parcheando solo `_password_login` y `_discover` se evita TODA la red y todo el sistema de
ficheros del flujo: son las dos funciones que el propio módulo aísla para eso.
"""

from __future__ import annotations

from unittest.mock import patch

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import issue_registry as ir
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
import requests

from custom_components.ebro.config_flow import (
    SECTION_ADVANCED,
    CannotConnect,
    _password_login,
)
from custom_components.ebro.const import (
    CONF_AREA_CODE,
    CONF_PASSWORD,
    CONF_PHONE,
    CONF_PIN,
    CONF_POLL_PARKED,
    CONF_TUSERID,
    CONF_VEHICLE_NAME,
    CONF_VIN,
    DOMAIN,
)
from custom_components.ebro.core import ebro_login

from .const import ENTRY_DATA, ENTRY_OPTIONS, TEST_PHONE, TEST_PIN, TEST_TUSERID, TEST_VIN

OTRO_VIN = "LSJA0000000000002"

USER_INPUT = {
    CONF_PHONE: TEST_PHONE,
    CONF_PASSWORD: "contrasena",
    CONF_PIN: TEST_PIN,
    CONF_AREA_CODE: "34",
    # Los ajustes internos van en una SECCIÓN plegada. La interfaz siempre la envía (con sus
    # valores por defecto dentro), aunque el usuario no la despliegue, así que el formulario de
    # prueba tiene que mandarla igual: vacía, para que los defaults del esquema la rellenen.
    SECTION_ADVANCED: {},
}

POLL_INPUT = {
    CONF_POLL_PARKED: 0,
    "poll_plugged_min": 30,
    "poll_charging_min": 15,
    "poll_moving_min": 3,
    "poll_moving_idle_min": 5,
    "plugged_wait_max_min": 0,
}


@pytest.fixture
def mock_flow_backend():
    """Corta las dos únicas costuras del flujo hacia red/disco."""
    with (
        patch(
            "custom_components.ebro.config_flow._password_login",
            return_value=(True, "ok"),
        ) as login,
        patch(
            "custom_components.ebro.config_flow._discover",
            return_value=(True, TEST_TUSERID, [TEST_VIN], "ok"),
        ) as discover,
        patch(
            "custom_components.ebro.config_flow._finalize_token", return_value=True
        ) as finalize,
        patch("custom_components.ebro.config_flow._cleanup_pending") as cleanup,
        patch("custom_components.ebro.async_setup_entry", return_value=True),
    ):
        yield {
            "login": login,
            "discover": discover,
            "finalize": finalize,
            "cleanup": cleanup,
        }


# ───────────────────────── alta ─────────────────────────


@pytest.mark.usefixtures("mock_flow_backend")
async def test_alta_con_un_vehiculo(hass: HomeAssistant) -> None:
    """Camino feliz: con un solo VIN se salta la selección y se va directo a los intervalos."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input=USER_INPUT
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "poll"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input=POLL_INPUT
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == f"Ebro Auto ({TEST_VIN})"

    entry = result["result"]
    assert entry.unique_id == TEST_VIN
    assert entry.data[CONF_VIN] == TEST_VIN
    assert entry.data[CONF_TUSERID] == TEST_TUSERID
    assert entry.options == POLL_INPUT


async def test_alta_con_varios_vehiculos(
    hass: HomeAssistant, mock_flow_backend
) -> None:
    """Con más de un VIN aparece el paso de selección."""
    mock_flow_backend["discover"].return_value = (
        True,
        TEST_TUSERID,
        [TEST_VIN, OTRO_VIN],
        "ok",
    )

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}, data=USER_INPUT
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "select_vehicle"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input={CONF_VIN: OTRO_VIN}
    )
    assert result["step_id"] == "poll"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input=POLL_INPUT
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == OTRO_VIN


@pytest.mark.parametrize(
    ("failed", "error"),
    [
        ("login", "login_failed"),
        ("unavailable", "cannot_connect"),
        ("discover", "no_vehicle"),
    ],
)
async def test_errores_y_recuperacion(
    hass: HomeAssistant, mock_flow_backend, failed: str, error: str
) -> None:
    """Cada error debe mostrar el formulario otra vez Y permitir completar el alta después.

    La recuperación es tan importante como el error: un flujo que quede en un callejón sin
    salida obliga al usuario a empezar de cero.
    """
    if failed == "login":
        mock_flow_backend["login"].return_value = (False, "credenciales incorrectas")
    elif failed == "unavailable":
        # una pasarela caída no es una contraseña rechazada
        mock_flow_backend["login"].side_effect = CannotConnect("HTTP 502: <html>Bad Gateway</html>")
    else:
        mock_flow_backend["discover"].return_value = (False, "", [], "cuenta sin coches")

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}, data=USER_INPUT
    )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {"base": error}
    # el motivo real del backend se le enseña al usuario (placeholder de strings.json)
    assert result["description_placeholders"]["reason"]
    # y el token a medias se borra: si no, un reintento partiría de una credencial inservible
    mock_flow_backend["cleanup"].assert_called()

    # recuperación
    mock_flow_backend["login"].side_effect = None
    mock_flow_backend["login"].return_value = (True, "ok")
    mock_flow_backend["discover"].return_value = (True, TEST_TUSERID, [TEST_VIN], "ok")

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input=USER_INPUT
    )
    assert result["step_id"] == "poll"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input=POLL_INPUT
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_descubrimiento_sin_vins_es_no_vehicle(
    hass: HomeAssistant, mock_flow_backend
) -> None:
    """`d_ok=True` pero lista vacía cuenta igualmente como «ningún vehículo»."""
    mock_flow_backend["discover"].return_value = (True, TEST_TUSERID, [], "sin coches")

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}, data=USER_INPUT
    )

    assert result["errors"] == {"base": "no_vehicle"}


@pytest.mark.usefixtures("mock_flow_backend")
async def test_ya_configurado(hass: HomeAssistant) -> None:
    """El duplicado se detecta ANTES de pedir los intervalos, para no hacer rellenar en balde."""
    MockConfigEntry(
        domain=DOMAIN, data=ENTRY_DATA, options=ENTRY_OPTIONS, unique_id=TEST_VIN
    ).add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}, data=USER_INPUT
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_token_no_movible_aborta(hass: HomeAssistant, mock_flow_backend) -> None:
    """Sin el token en su ruta definitiva la integración no podría hablar con el coche: mejor
    abortar que crear una entrada rota."""
    mock_flow_backend["finalize"].return_value = False

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}, data=USER_INPUT
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input=POLL_INPUT
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "token_move_failed"


@pytest.mark.usefixtures("mock_flow_backend")
async def test_intervalos_fuera_de_rango(hass: HomeAssistant) -> None:
    """0–1440 minutos: un intervalo de 2 días no tendría sentido y el backend lo sufriría."""
    import voluptuous as vol

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}, data=USER_INPUT
    )

    with pytest.raises(vol.Invalid):
        await hass.config_entries.flow.async_configure(
            result["flow_id"], user_input={**POLL_INPUT, CONF_POLL_PARKED: 5000}
        )


# ───────────────────────── reconfiguración del PIN ─────────────────────────


async def test_reconfigure_cambia_el_pin_y_limpia_el_bloqueo(
    hass: HomeAssistant, mock_core, issue_registry: ir.IssueRegistry
) -> None:
    """Reconfigurar es el gesto explícito de remedio: borra el Repair y pone a cero el
    anti-bloqueo, AUNQUE el usuario reintroduzca el mismo PIN.

    Sin el reseteo se quedaría parado —sin ninguna señal— hasta que venciera la ventana.
    """
    entry = MockConfigEntry(
        domain=DOMAIN, data=ENTRY_DATA, options=ENTRY_OPTIONS, unique_id=TEST_VIN
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    coordinator = entry.runtime_data
    coordinator.session.raise_pin_issue("PIN rechazado")
    assert issue_registry.async_get_issue(DOMAIN, f"pin_wrong_{entry.entry_id}")

    with patch.object(coordinator.ctx, "reset_pin_lockout") as reset:
        result = await entry.start_reconfigure_flow(hass)
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "reconfigure"

        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], user_input={CONF_PIN: "9876"}
        )
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_PIN] == "9876"
    reset.assert_called_once()
    assert issue_registry.async_get_issue(DOMAIN, f"pin_wrong_{entry.entry_id}") is None


@pytest.mark.usefixtures("mock_core")
async def test_reconfigure_pin_vacio(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN, data=ENTRY_DATA, options=ENTRY_OPTIONS, unique_id=TEST_VIN
    )
    entry.add_to_hass(hass)

    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input={CONF_PIN: "   "}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "pin_required"}


# ───────────────────────── reautenticación ─────────────────────────


async def test_reauth_ok(hass: HomeAssistant, mock_core, mock_flow_backend) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN, data=ENTRY_DATA, options=ENTRY_OPTIONS, unique_id=TEST_VIN
    )
    entry.add_to_hass(hass)

    result = await entry.start_reauth_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reauth_confirm"
    # el formulario recuerda al usuario CON QUÉ cuenta está reautenticando
    assert result["description_placeholders"]["phone"] == TEST_PHONE

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input={CONF_PASSWORD: "contrasena-nueva"}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_PASSWORD] == "contrasena-nueva"


async def test_reauth_login_fallido_y_recuperacion(
    hass: HomeAssistant, mock_core, mock_flow_backend
) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN, data=ENTRY_DATA, options=ENTRY_OPTIONS, unique_id=TEST_VIN
    )
    entry.add_to_hass(hass)
    mock_flow_backend["login"].return_value = (False, "contraseña incorrecta")

    result = await entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input={CONF_PASSWORD: "mala"}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "login_failed"}

    mock_flow_backend["login"].return_value = (True, "ok")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input={CONF_PASSWORD: "buena"}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"


async def test_reauth_token_no_movible(
    hass: HomeAssistant, mock_core, mock_flow_backend
) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN, data=ENTRY_DATA, options=ENTRY_OPTIONS, unique_id=TEST_VIN
    )
    entry.add_to_hass(hass)
    mock_flow_backend["finalize"].return_value = False

    result = await entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input={CONF_PASSWORD: "nueva"}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "token_move_failed"}


# ───────────────────────── options flow ─────────────────────────


@pytest.mark.usefixtures("mock_core")
async def test_options_flow(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN, data=ENTRY_DATA, options=ENTRY_OPTIONS, unique_id=TEST_VIN
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"

    nuevas = {**POLL_INPUT, CONF_POLL_PARKED: 45, CONF_VEHICLE_NAME: "Mi Ebro"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], user_input=nuevas
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_POLL_PARKED] == 45
    assert entry.options[CONF_VEHICLE_NAME] == "Mi Ebro"


@pytest.mark.usefixtures("mock_core")
async def test_el_override_del_nombre_llega_al_dispositivo(hass: HomeAssistant) -> None:
    """El apodo de las opciones gana sobre el de `entry.data`; el dispositivo se identifica
    por VIN, así que renombrarlo no toca ni entity_id ni histórico."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data=ENTRY_DATA,
        options={**ENTRY_OPTIONS, CONF_VEHICLE_NAME: "Mi coche"},
        unique_id=TEST_VIN,
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.runtime_data.vehicle_name == "Mi coche"


async def test_reauth_sin_respuesta_del_servidor_es_cannot_connect(
    hass: HomeAssistant, mock_core, mock_flow_backend
) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN, data=ENTRY_DATA, options=ENTRY_OPTIONS, unique_id=TEST_VIN
    )
    entry.add_to_hass(hass)
    mock_flow_backend["login"].side_effect = CannotConnect("HTTP 503: ")

    result = await entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input={CONF_PASSWORD: "x"}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


@pytest.mark.parametrize(
    "error",
    [ebro_login.LoginUnavailable("HTTP 502: <html>"), requests.ConnectionError("sin red")],
)
def test_password_login_convierte_la_falta_de_respuesta_en_cannot_connect(
    hass: HomeAssistant, error: Exception
) -> None:
    with (
        patch.object(ebro_login, "password_login", side_effect=error),
        pytest.raises(CannotConnect),
    ):
        _password_login(hass, {"phone": "600000000", "password": "x"})


# ───────────────────────── marcas (traspaso de EVbro, E7) ─────────────────────────


async def test_una_cuenta_omoda_entra_con_su_nube(hass: HomeAssistant, mock_flow_backend) -> None:
    from custom_components.ebro.core import brands

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER},
        data={**USER_INPUT, "brand": "omoda_jaecoo", CONF_PHONE: "a@b.nl"},
    )
    assert result["step_id"] == "poll"
    datos = mock_flow_backend["login"].call_args[0][1]
    assert datos["brand"] == "omoda_jaecoo" and datos["bff"] == brands.OMODA_JAECOO.bff_host

    result = await hass.config_entries.flow.async_configure(result["flow_id"], user_input=POLL_INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == f"Omoda / Jaecoo ({TEST_VIN})"


@pytest.mark.parametrize(("marca", "nombre"), [("chery", "Chery"), ("lepas", "Lepas")])
async def test_una_cuenta_chery_o_lepas_pide_antes_su_canal_a_la_nube(
    hass: HomeAssistant, mock_flow_backend, marca: str, nombre: str
) -> None:
    from custom_components.ebro.core import brands

    with patch(
        "custom_components.ebro.core.default_env.fetch",
        return_value={"channel_id": "5", "country_id": "7", "tsp_env": "0"},
    ) as fetch:
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_USER}, data={**USER_INPUT, "brand": marca})
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], user_input=POLL_INPUT)

    fetch.assert_called_once()
    assert mock_flow_backend["login"].call_args[0][1]["bff"] == brands.get(marca).bff_host
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == f"{nombre} ({TEST_VIN})"
    assert (result["data"]["channel_id"], result["data"]["country_id"]) == ("5", "7")


@pytest.mark.parametrize(
    ("respuesta", "error"),
    [({"channel_id": "5", "country_id": "7", "tsp_env": "1"}, "brand_env"), (None, "cannot_connect")],
)
async def test_si_la_nube_de_chery_no_da_un_canal_usable_no_se_entra(
    hass: HomeAssistant, mock_flow_backend, respuesta, error
) -> None:
    from custom_components.ebro.core import default_env

    efecto = {"return_value": respuesta} if respuesta else {
        "side_effect": default_env.DefaultEnvError("sin canal")}
    with patch("custom_components.ebro.core.default_env.fetch", **efecto):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_USER}, data={**USER_INPUT, "brand": "chery"})

    assert result["errors"] == {"base": error}
    mock_flow_backend["login"].assert_not_called()


@pytest.mark.parametrize(
    ("marca", "identificador", "llamada"),
    [
        ("ebro", "+34 600 000 000", "password_login"),
        ("omoda_jaecoo", "a@b.nl", "form_password_login"),
        ("chery", "600000000", "form_password_login"),
        ("lepas", "a@b.es", "form_password_login"),
    ],
)
def test_cada_marca_entra_con_su_login(hass: HomeAssistant, marca, identificador, llamada) -> None:
    with (
        patch.object(ebro_login, "password_login", return_value=(False, "no")) as query,
        patch.object(ebro_login, "form_password_login", return_value=(False, "no")) as body,
    ):
        _password_login(hass, {"brand": marca, "phone": identificador, "password": "x",
                               "area_code": "34"})
    usado = query if llamada == "password_login" else body
    otro = body if usado is query else query
    usado.assert_called_once()
    otro.assert_not_called()
    if llamada == "password_login":
        assert usado.call_args[0][0] == "34600000000"   # sin «+» ni espacios
    else:
        tipo = "email" if "@" in identificador else "phone"
        assert usado.call_args[1]["login_type"] == tipo
