#!/usr/bin/env python3
"""El taskId: cómo se consigue, y por qué hay que tener cuidado al pedirlo.

Ningún comando parte sin un `taskId` validado por `checkPassword`, y `checkPassword` verifica
el PIN de comandos contra el backend de Chery. **Cada verificación fallida incrementa un
contador de errores del lado de Chery**, y superado el umbral la cuenta se bloquea — un bloqueo
que no se resuelve desde Home Assistant. De ahí que este módulo haga tres cosas antes de
preguntar:

1. si el PIN está vacío, falla ANTES de tocar el backend: un PIN no configurado no es un
   intento erróneo y no debe consumir umbral;
2. reutiliza el taskId en caché mientras siga vivo, porque generarlo es la parte lenta de cada
   comando — así la mayoría se convierten en una sola POST firmada;
3. serializa el intento entero (guarda + llamada de red + actualización del contador) dentro de
   `PinLockout.attempt()`, de modo que la condición de carrera no es expresable.

Era la mitad de `commands.py`, mezclado con el catálogo y con el envío. Aquí tiene archivo
propio porque es lo que más cuidado merece del componente entero.
"""
import hashlib
import logging
import os
import re
import time

from . import ebro_auth as A, routing, wake
from .errors import CommandError
from .http import bff_post
from .pin_lockout import PinLockedError, PinRejectedError

_LOGGER = logging.getLogger(__name__)

# anti-bloqueo: para tras N checkPassword fallidos consecutivos dentro de una ventana, para no
# hacer saltar el bloqueo del PIN de la CUENTA Chery (cada PIN erróneo incrementa los errores
# de su lado, y ese bloqueo no se resuelve desde Home Assistant).
#
# El estado y su lock viven ahora dentro de `PinLockout` (core/pin_lockout.py): la única forma
# de generar es `attempt()`, que serializa guarda + POST + actualización del contador.
# El contador vive en `ctx.lockout` — uno por vehículo. De lo contrario, con dos coches
# configurados los errores de PIN de uno bloquearían los comandos del otro.
#
# Las generaciones SOLAPADAS se cuentan en `ctx.state` (ver context.py): es estado por
# vehículo, no de proceso.
# la clasificación de checkPassword POR CÓDIGO vive ahora en `routing.py` (tabla única). Antes
# era «todo lo que no da un taskId = PIN erróneo», que es falso y hace dos daños: propone el
# remedio equivocado al usuario y cuenta hacia el anti-bloqueo un error que con el PIN no tiene
# nada que ver.


def reset_pin_lockout(ctx) -> None:
    """Pone a cero el contador anti-bloqueo de los PIN erróneos (y el taskId en caché).

    El estado vive en memoria, no en el config entry: un simple reload del entry (ej. tras
    corregir el PIN) NO lo pone a cero, así que sin esta llamada los comandos quedarían
    bloqueados hasta que venza la ventana o se reinicie HA. Se invoca en cada reconfiguración
    del PIN (config flow / Repair)."""
    ctx.reset_pin_lockout()


def _mint_taskid(ctx, tuid):
    """Genera un taskId. Con el monitor apagado es un paso directo a `_mint_taskid_impl`.

    Con el monitor encendido observa DOS cosas que en el log no se ven: las generaciones
    concurrentes (`pin_fail_concurrent`, la carrera que acerca el bloqueo de la cuenta) y el
    resultado real de checkPassword con el código EN CRUDO del backend — la única forma de
    distinguir un PIN realmente erróneo de un rechazo por permisos/parámetros. El PIN nunca se
    registra, en ninguna forma."""
    if ctx.diag_hook is None:
        return _mint_taskid_impl(ctx, tuid)
    with ctx.state.mint_inflight_lock:
        ctx.state.mint_inflight += 1
        inflight = ctx.state.mint_inflight
    if inflight > 1:
        ctx.diag("pin_fail_concurrent", inflight=inflight)
    try:
        tid = _mint_taskid_impl(ctx, tuid)
        ctx.diag("pin_event", outcome="ok", pin_fail_n=ctx.lockout.failed_attempts)
        return tid
    except CommandError as err:
        # "fail" = el backend respondió y rechazó; "empty" = PIN no configurado;
        # "blocked" = anti-bloqueo saltado. Los dos últimos NO han interrogado al backend:
        # distinguirlos importa, porque solo "fail" acerca el bloqueo de la cuenta. Se clasifica
        # por el marcador del mensaje, no por la presencia del código: un rechazo puede llegar
        # también sin código, y acabaría confundido con un bloqueo.
        code = getattr(err, "code", None)
        if "checkPassword" in str(err):
            outcome = "fail"
        elif not (ctx.pin or "").strip():
            outcome = "empty"
        else:
            outcome = "blocked"
        ctx.diag("pin_event", outcome=outcome, reason=getattr(err, "reason", None), cp_code=code,
                 pin_fail_n=ctx.lockout.failed_attempts,
                 pin_fail_max=ctx.lockout.max_failures)
        raise
    except Exception as err:
        ctx.diag("pin_event", outcome="error", err_type=type(err).__name__)
        raise
    finally:
        with ctx.state.mint_inflight_lock:
            ctx.state.mint_inflight -= 1


def _mint_taskid_impl(ctx, tuid):
    """Genera un taskId con la cadena BFF de la app (queryList→setVecDefault→checkPassword).
       FIX (2026-06-20): scene=0 (NO 2) → el taskId generado es aceptado por tspconsole
       (airControl A00079). scene=2 daba A00089; scene=1 A00089; scene>=3 A00546.

       Rechaza la generación si el PIN está vacío (NO llama a checkPassword en vacío) y se
       auto-bloquea tras demasiados PIN erróneos consecutivos para evitar el bloqueo de la cuenta.

       En caso de fallo lanza SIEMPRE CommandError con `reason` ("pin" o "reauth") para que el
       coordinator pueda enrutar el remedio correcto (reconfig PIN vs reautenticación)."""
    # PIN ausente: se falla ANTES de entrar en el anti-bloqueo. Un PIN no configurado no es un
    # intento erróneo — no debe consumir el umbral ni tocar el backend.
    if not (ctx.pin or "").strip():
        raise CommandError(
            "PIN de comandos no configurado — configúralo en los ajustes de la integración",
            reason="pin", kind="pin_missing")
    return mint_with_pin(ctx, tuid, ctx.pin)


# `scene` de checkPassword: para qué es el taskId. 0 = órdenes (la pantalla de control de la
# app; 1 y 2 dan A00089 en una orden). 2 = la pantalla de ajustes del coche, el valor por
# defecto de la app (`RusApiService.checkPassword`, `int scene = 2`): cambiar el PIN necesita un
# taskId de esa escena (uno de scene 0 dio A00089 el 24-11-2026).
SCENE_COMMANDS = 0
SCENE_CAR_SETTINGS = 2


def mint_with_pin(ctx, tuid, pin, scene=SCENE_COMMANDS):
    """Genera un taskId con un PIN dado (el guardado, o uno recién tecleado: cambiar el PIN en
    la nube prueba así el PIN actual) para una `scene` dada. Con el mismo anti-bloqueo que
    cualquier orden."""
    # `attempt()` toma el lock, aplica la guarda y lo mantiene durante toda la llamada de red.
    # Es la única forma de generar: la condición de carrera ya no es expresable.
    try:
        with ctx.lockout.attempt(pin) as attempt:
            return _checkpassword(ctx, tuid, attempt, pin, scene)
    except PinRejectedError:
        raise CommandError(
            "Ebro ya rechazó este PIN de comandos y no se vuelve a probar — guarda el PIN "
            "correcto en los ajustes de la integración",
            reason="pin", kind="pin_rejected") from None
    except PinLockedError as locked:
        raise CommandError(
            f"PIN de comandos bloqueado temporalmente ({locked.attempts} intentos erróneos) — "
            "vuelve a configurar el PIN en los ajustes de la integración y reinténtalo",
            reason="pin", kind="pin_locked") from None


def encode_pin(pin: str) -> str:
    """Cómo manda la app un PIN (`checkPassword.password`, `changePassword.newPassword`):
    SM4 de su MD5."""
    return A.sm4_code(hashlib.md5(pin.encode()).hexdigest(), "padRight32")


def _checkpassword(ctx, tuid, attempt, pin=None, scene=SCENE_COMMANDS):
    """La cadena BFF propiamente dicha. Corre con el lock del anti-bloqueo ya tomado; declara
    el resultado en `intento` SOLO cuando es realmente atribuible al PIN."""
    from . import vehicles

    access = wake._access_token(ctx)
    extra = {"Authorization": f"Bearer {access}",
             "Content-Type": "application/json; charset=UTF-8",
             "Accept": "application/json, text/plain, */*"}

    def bff(path, body):
        return bff_post(ctx, path, body, headers=A.headers_post(path, extra=extra, ctx=ctx))

    # La cadena exacta de la app: listar los vehículos, fijar el nuestro como predeterminado y
    # solo entonces verificar el PIN. Saltarse los dos primeros pasos hace que checkPassword
    # responda sin taskId.
    vehicles.query_list(ctx)
    bff("/tsp/v1/app/vmc/setVecDefault", {"vin": ctx.vin})
    password = encode_pin(pin if pin is not None else ctx.pin)
    # El cuerpo PROBADO, el mismo desde el prototipo anterior al repositorio. Se probaron
    # encima `passwordType` y los cinco campos de identificación de cliente que la app manda
    # (deviceId, platform, source, terminalType, appVersion): el servidor contestó exactamente
    # lo mismo, `code=1 'A07908'`, con todos y con ninguno.
    #
    # Se retiran en vez de dejarse «por si acaso». Esta petición es la que cierra el coche de
    # alguien, y añadirle campos inventados que no se han visto funcionar NUNCA no es cautela:
    # es riesgo sin contrapartida. Quedan en el historial por si algún día hay información nueva.
    cuerpo = {"vin": ctx.vin, "tUserId": str(tuid), "channelId": ctx.channel_id,
              "password": password, "needDecode": 0, "scene": scene, "type": 0}
    j = bff("/tsp/v1/app/cpm/checkPassword", cuerpo)
    data = j.get("data") if isinstance(j.get("data"), dict) else {}
    tid = data.get("taskId") or j.get("taskId")
    if tid:
        attempt.success()      # el PIN es correcto → el umbral vuelve a cero
        return tid

    # ningún taskId: distingo la CAUSA para enrutar el remedio correcto.
    code = j.get("code")
    # DIAGNÓSTICO (2026-07-06): el código/mensaje EN CRUDO de checkPassword es la ÚNICA forma de
    # saber si es de verdad un PIN erróneo u otra causa (permisos del vehículo, parámetros scene/
    # channelId, backend). Hasta ahora NO se registraba → en el log el anti-bloqueo decía solo
    # "PIN erróneos", que es nuestra INFERENCIA. Ahora registramos code + message reales (campos
    # no sensibles).
    cp_msg = str(j.get("message") or j.get("msg") or "").strip()
    detail = f"code={code}" + (f" '{cp_msg[:100]}'" if cp_msg else "")
    _LOGGER.warning("[taskId] checkPassword NO devolvió un taskId → %s "
                    "(respuesta cruda del servidor; si no es un PIN erróneo, la causa está aquí)", detail)

    # una única consulta a la tabla decide el remedio Y si contar para el bloqueo. Antes eran
    # dos `if` sobre conjuntos separados más una rama por defecto: tres puntos que mantener
    # alineados a mano, y ahí es donde la clasificación se había torcido.
    # Se clasifica por el dato MÁS específico. Este backend contesta `code=1` —su rechazo
    # genérico, el mismo que devuelve un queryList mal formado— y pone el código real en el
    # `message`. Clasificar por el `1` mandaba todo a la regla por defecto, que culpa al PIN y
    # gasta un intento del anti-bloqueo: así se acusó durante horas a un PIN que era correcto.
    especifico = cp_msg if re.fullmatch(r"A\d{5}", cp_msg) else code
    outcome = routing.classify(especifico, routing.CONTEXT_CHECKPASSWORD)
    if outcome.counts_for_lockout:
        attempt.record_failure()
    kind = {routing.REASON_PIN: "pin_wrong", routing.REASON_CONFIG: "not_pin",
            routing.REASON_REAUTH: "session"}.get(outcome.reason, "no_answer")
    raise CommandError(_checkpassword_message(outcome, detail),
                       code=str(code) if code else None, reason=outcome.reason, kind=kind)


def _checkpassword_message(outcome, detail: str) -> str:
    """Mensaje para el usuario, coherente con el remedio que se propondrá.

    Separado de la decisión a propósito: el texto se puede reescribir o traducir sin tocar el
    enrutado, y viceversa."""
    if outcome.reason == routing.REASON_REAUTH:
        return (f"Sesión caducada [checkPassword {detail}] — vuelve a autenticarte desde el "
                "aviso de Home Assistant")
    if outcome.reason == routing.REASON_CONFIG:
        return (f"Comando rechazado por el servidor [checkPassword {detail}] — no es el PIN: "
                "la cuenta no tiene permiso sobre este coche o la petición fue "
                "rechazada. Reinténtalo más tarde; si persiste se necesitan los logs.")
    if outcome.reason is None:
        # Sin código, o un rechazo del coche (ocupado…): la nube no ha dicho nada del PIN, así
        # que no se le echa la culpa.
        return (f"La nube de Ebro no dio permiso para la orden [checkPassword {detail}] — no "
                "parece cosa del PIN: reinténtalo en unos minutos.")
    return (f"PIN de comandos rechazado por el servidor [checkPassword {detail}] — vuelve a "
            "configurarlo en los ajustes de la integración")


# Caché en memoria del taskId. Generarlo implica hacer toda la vuelta de checkPassword (PIN):
# es la parte LENTA de cada comando. Pero el taskId sigue siendo válido un rato → lo reutilizamos y lo
# solo lo regeneramos cuando el coche lo rechaza (TASKID_INVALID) o vence el TTL. Así la mayoría
# de los comandos se convierte en una sola POST firmada en vez de PIN + POST.
# la caché vive en `ctx.estado` — el taskId está ligado al PIN y al VIN, así que no es
# compartible entre vehículos (antes lo era, y suponía un comando hacia el coche equivocado).

# Códigos con los que el coche dice "este taskId no vale" → se regenera y se reintenta una vez.
# Derivado de la tabla única, ya no es una lista paralela.
TASKID_INVALID = routing.TASKID_INVALID


def _owner(ctx, tuid) -> str:
    """Huella de la pareja para la que se generó un taskId (el tUserId de la cuenta y el PIN).
    Nunca el PIN en sí."""
    return hashlib.sha256(f"{tuid}\0{ctx.pin or ''}".encode()).hexdigest()


def remember_taskid(ctx, tuid, tid) -> None:
    """Guarda en caché un taskId recién generado, ligado a la cuenta y al PIN con que se generó."""
    ctx.state.taskid = tid
    ctx.state.taskid_ts = time.time()
    ctx.state.taskid_owner = _owner(ctx, tuid)


def invalidate_taskid(ctx):
    """Descarta el taskId en caché (el coche lo ha rechazado como no válido/caducado)."""
    ctx.invalidate_taskid()


def get_taskid(ctx, tuid, emit=lambda m: None, force_mint=False):
    """Fuente del taskId, en orden: archivo piggyback → caché → checkPassword generado.
    `force_mint=True` salta archivo/caché y genera uno nuevo (usado en el retry tras un rechazo:
    reusar la misma fuente rechazada daría de nuevo el mismo error)."""
    if not force_mint:
        try:
            if os.path.exists(ctx.taskid_file):
                with open(ctx.taskid_file) as fh:
                    v = fh.read().strip()
                if v:
                    return v, "file"
        except OSError:
            pass
        # solo para la MISMA pareja cuenta + PIN: antes, uno generado con un PIN o una cuenta
        # podía salir con una orden de otra
        if (ctx.state.taskid and (time.time() - ctx.state.taskid_ts) < ctx.taskid_ttl
                and ctx.state.taskid_owner == _owner(ctx, tuid)):
            return ctx.state.taskid, "cache"
    if ctx.mint_taskid:
        emit("generando taskId (checkPassword)…")
        try:
            tid = _mint_taskid(ctx, tuid)
        except CommandError as e:
            # PIN erróneo / anti-bloqueo / sesión: publica el detalle y PROPAGA → send() lo deja
            # subir con su `reason` para el enrutado del remedio.
            emit(str(e))
            raise
        except OSError as e:
            # Ha fallado la red (o una pasarela): no se ha dicho nada del PIN, así que no se
            # manda al usuario a cambiarlo.
            emit(f"checkPassword sin respuesta: {e}")
            _LOGGER.warning("checkPassword sin respuesta para %s: %s", ctx.vin[-6:], e)
            raise CommandError(
                f"No se pudo comprobar el PIN con la nube de Ebro ({type(e).__name__}): "
                "reinténtalo en unos minutos.", kind="pin_unreachable") from e
        except Exception as e:
            emit(f"checkPassword falló: {e}")
            _LOGGER.warning("checkPassword falló para %s: %s", ctx.vin[-6:], e)
            raise CommandError(
                "PIN de comandos no verificable — vuelve a configurarlo en los ajustes "
                f"de la integración ({type(e).__name__})", reason="pin",
                kind="pin_unverifiable") from e
        if tid:
            remember_taskid(ctx, tuid, tid)
            return tid, "checkPassword"
    return None, "none"


