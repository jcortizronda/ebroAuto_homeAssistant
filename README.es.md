# Ebro Auto — Integración para Home Assistant

**🌍 Idioma:** [English](README.md) · **Español**

[![HACS Default][hacsbadge]][hacs]
[![GitHub release][releasebadge]][releases]
[![Validate][validatebadge]][validate]
[![License: MIT][licensebadge]](LICENSE)
[![GitHub stars][starsbadge]][stars]

Controla y consulta tu coche **Ebro** desde Home Assistant, sin depender de la app oficial.

También admite, **de forma experimental**, las cuentas de **Omoda / Jaecoo**, **Chery** (Tiggo) y
**Lepas** en Europa: usan la misma nube que Ebro con otras constantes. Ver [Otras marcas](#otras-marcas-experimental).

> ⚠️ **Proyecto no oficial.** Uso estrictamente personal, sobre tu propio vehículo y tu propia
> cuenta. No está afiliado ni respaldado por Ebro, Chery ni Home Assistant.

<p align="center">
  <img src="examples/card-overview.png" alt="Tarjeta resumen del vehículo" width="200">
  <img src="examples/card-status.png" alt="Puertas, ventanillas y avisos" width="200">
  <img src="examples/card-tyres.png" alt="Presión y temperatura de neumáticos" width="200">
  <img src="examples/card-charging.png" alt="Estado de carga" width="200">
</p>

---

## Qué puedes hacer

**Ver** (sensores): batería, autonomía eléctrica y de combustible, cuentakilómetros total y
eléctrico, presión y
temperatura de los cuatro neumáticos, estado y tiempo de carga, ubicación en el mapa, y el estado de
puertas, ventanillas, maletero, capó, techo y cierre centralizado. También los **avisos del coche**
de la nube: alarma antirrobo, personas o animales dentro y batería de 12 V baja.

**Controlar** (necesita el PIN del vehículo): abrir y cerrar el coche, climatización con temperatura
ajustable, asientos y volante calefactables, parabrisas térmico, desempañado del parabrisas con aire,
luneta, purificador de aire, **calefacción rápida**, maletero, ventanillas, techo (abrir, cerrar y
ventilar), alarma, carga programada con límite de batería, **parar una carga en curso**, **salida
programada** (prepara la batería para la hora a la que sales), localizar el coche por GPS y hacerlo
sonar y parpadear.

Y sin PIN: **enviar un destino al coche**, como «Enviar al coche» del mapa de la app.

Si la nube dice que tu coche **no tiene** alguna de estas funciones (por ejemplo, un S700 sin volante
calefactado), la integración no crea su control. Ver [Funciones que tu coche no tiene](#funciones-que-tu-coche-no-tiene).

---

## Instalación

[![Abre tu instancia de Home Assistant y este repositorio en HACS.][hacsrepobadge]][hacsrepo]

### Opción A — HACS (recomendada)

Ebro Auto está en el catálogo de HACS, así que no hace falta añadir ningún repositorio personalizado:

1. En Home Assistant, abre **HACS** (se llama **Marketplace** desde Home Assistant 2026.11).
2. Busca **Ebro Auto** y descárgala.
3. **Reinicia** Home Assistant.

### Opción B — Manual
1. Copia la carpeta `custom_components/ebro/` dentro de `config/custom_components/`.
2. **Reinicia** Home Assistant.

---

## Configuración

Tras instalar y reiniciar: **Ajustes → Dispositivos y servicios → Añadir integración → Ebro Auto**.

[![Abre tu instancia de Home Assistant y empieza a configurar una nueva integración.][configflowbadge]][configflow]

### Paso 1 — tu cuenta

- **Marca**: Ebro por defecto. Omoda / Jaecoo, Chery y Lepas son experimentales.
- **Teléfono** de tu cuenta Ebro, con el prefijo del país. Con Omoda / Jaecoo, Chery y Lepas puedes poner
  también el **correo** de la cuenta.
- **Contraseña** de la cuenta.
- **PIN** de comandos remotos: el mismo que te pide la app para abrir o cerrar el coche.

> ⚠️ **Mejor con la cuenta del titular del vehículo.** Con una cuenta secundaria todo funciona
> salvo una cosa: el coche no le envía avisos, así que puertas, cierre y maletero no se actualizan
> solos. Tiene solución —ver [Cuentas secundarias](#cuentas-secundarias)— y la integración te
> avisa sola si detecta que es tu caso.

Hay además un desplegable **«Avanzado»** con los servidores y el canal. Viene relleno con los
valores de Ebro para Europa; si eliges otra marca se usan los suyos. No lo toques salvo que te lo
pidan para diagnosticar algo.

El VIN y el resto de datos se detectan solos al iniciar sesión. Home Assistant guarda la sesión y la
renueva por su cuenta: no tendrás que volver a escribir la contraseña salvo que caduque.

Las credenciales se guardan **únicamente en tu Home Assistant**. No hay ningún servidor intermedio.

### Paso 2 — cada cuánto consultar

La integración te pregunta cada cuánto pedir los datos que el coche no envía solo (batería,
autonomía, cuentakilómetros…). Puedes cambiarlo luego en **Configurar**. Todo en **minutos**, y
**0 significa no consultar** en ese estado:

| Cuando el coche está… | Por defecto |
|---|---|
| **Parado** | **0 — no se consulta** |
| **Enchufado** (cable puesto, aún sin cargar) | 30 min |
| **Cargando** | 15 min |
| **En marcha** | 3 min |
| **En marcha detenido** (semáforo, o te bajas con el coche encendido) | 5 min |
| **Tope enchufado sin cargar** (deja de consultar si el cable no llega a cargar) | 0 — sin límite |

Subir el valor de **Parado** es perfectamente razonable si quieres que los números se refresquen
también con el coche aparcado: consultar no despierta el vehículo. Ver
[Cómo se actualizan los datos](#cómo-se-actualizan-los-datos).

---

## Cómo se actualizan los datos

Hay **dos formas** de que un dato llegue a Home Assistant, y saber cuál es cada una explica por qué
unas cosas se actualizan solas y otras no.

### 1. Lo que el coche envía solo

En cuanto cambian, el coche los manda y aparecen al momento, incluso con «Actualización
automática» apagada:

- Puertas, ventanillas, maletero, capó, techo y **cierre centralizado**
- Climatización, desempañadores, volante y asientos: encendido o apagado
- **Cable de carga** conectado y **motor** en marcha

> **Con una cuenta secundaria, nada de esta lista se actualiza solo.** El coche solo envía
> avisos a la cuenta del titular. Ver [Cuentas secundarias](#cuentas-secundarias).

### 2. Lo que hay que consultar

Los **números** no los envía el coche; hay que pedirlos:

- Batería, autonomía, cuentakilómetros y velocidad
- Tensión, corriente, tiempo y estado de carga
- Presión y temperatura de neumáticos, consumos y avisos

Y aquí está lo importante: **cuando la integración consulta, le pregunta a la nube de Ebro, no al
coche**. La nube guarda el último estado que el vehículo le comunicó, y eso es lo que devuelve. Con
el coche despierto ese estado es de hace segundos; con el coche aparcado y dormido puede ser de hace
un buen rato, porque mientras duerme no informa de nada nuevo.

El sensor **«Resultado sonda de ubicación»** cuenta cómo fue la última consulta:

| Estado | Qué significa |
|---|---|
| 🟢 En vivo · coche despierto | El coche está conectado; el dato es de ahora mismo |
| 🟡 Estado desde la nube · hace N min · coche dormido | El coche duerme; esto es lo último que la nube guardó, y de cuándo es |
| 🟠 Con datos, sin posición | Llegó la telemetría, pero la nube no tiene una ubicación reciente. Se resuelve con «Localizar coche (GPS)» |
| 🔴 Sin datos · … | La nube no ha devuelto nada, con el motivo |
| ⏳ Lectura reciente · espero N s | Se acaba de consultar; se espera un poco antes de repetir |
| 🔑 Sesión caducada · vuelve a autenticarte | Hay que volver a iniciar sesión |
| 🛰️ Consultando… | En curso; dura un instante |

La posición merece fila propia porque puede faltar aunque el resto llegue: la nube solo la tiene si
el coche se la ha comunicado. Si te hace falta al momento, «Localizar coche (GPS)» se la pide.

### Consultar no despierta el coche

Solo lo despiertan los **mandos**: abrir, cerrar, climatización, «Localizar coche (GPS)»… Consultar
no le pide nada al vehículo, así que puedes ajustar los intervalos con tranquilidad.

La única excepción es el botón **«Actualizar estado completo»**: enciende la climatización durante
un minuto a propósito, porque es la única forma de leer batería y cuentakilómetros reales con el
coche frío. Es, con diferencia, el que más consume: úsalo con moderación.

De ahí también la diferencia entre los dos botones de ubicación: **«Actualizar ubicación»** trae la
última posición conocida por la nube, mientras que **«Localizar coche (GPS)»** hace que el coche
informe de dónde está ahora mismo.

### La consulta automática

La controla el interruptor **«Actualización automática»**, y el ritmo cambia según lo que esté
haciendo el coche:

- **Enchufado y Cargando:** se detecta por el cable y por si está entrando corriente. Enchufado
  consulta despacio y, al empezar a cargar de verdad, pasa al ritmo de carga.
- **En marcha:** circulando, el coche envía avisos muy seguidos; eso, con el sistema eléctrico de
  tracción («alta tensión») encendido, es lo que la integración entiende como «en marcha». Si dejan
  de llegar pero el coche sigue encendido (un semáforo, o te bajas sin apagarlo), pasa a «en marcha
  detenido».
- **Parado:** el coche apagado del todo. Si dejas ese intervalo en 0, no se consulta nada hasta que
  el coche vuelva a dar señales.

Con el coche frío ninguna consulta obtiene batería ni cuentakilómetros reales, por mucho que bajes
los intervalos: hace falta que el coche esté encendido.

---

## Carga programada

La **hora de inicio** y la **duración** muestran la programación que tiene el coche, y puedes
cambiarlas desde Home Assistant. La hora la pones en tu **hora local**; la conversión se hace sola.
La duración es un selector **HH:MM**, así que puedes poner por ejemplo 02:15.

Al cambiarlas **no se envían solas**: pulsa **«Aplicar carga programada»** (o vuelve a activar el
interruptor «Carga programada») para mandárselas al coche.

El sensor **«Carga programada en el coche»** enseña lo que hay puesto en el vehículo, incluso si lo
cambiaste desde la app oficial: la hora, si está activada y qué días se aplica.

Con la **toma de carga rápida** (CCS2) conectada, «Cable de carga conectado» también se enciende: en
un cargador rápido el coche solo marca esa toma. La carga programada no funciona con la toma rápida
conectada: el coche no la aplica, aunque la integración te deja ponerla.

## Salida programada

El interruptor **«Salida programada»** y la hora **«Hora de salida»** son la función «Reserva tu
viaje» de la app oficial: el coche prepara la batería para esa hora (la app dice que empieza 1 h 30
min antes). Respeta los días que ya tuviera el coche (todos, si no tenía
ninguno); para cambiarlos, usa la app oficial. Como con la carga, la hora la pones en tu hora local y
el interruptor muestra lo que tiene el coche, aunque lo cambies desde la app oficial.

Que la batería llegue a calentarse de verdad no está comprobado; lo que sí se ha visto es que el
coche acepta y guarda la programación.

> Igual que la carga programada, el coche guarda la hora en UTC: tras el **cambio de hora** una
> salida a las 08:00 pasa a ser a las 09:00 hasta que la vuelvas a aplicar.

## Programar la carga desde una automatización

Las entidades de hora y duración **guardan una preferencia**: no mandan nada al coche hasta que
pulsas «Aplicar carga programada». Es a propósito — así mover un control por accidente no le da
órdenes al coche.

Para automatizaciones hay una acción que lo hace todo de una vez:

```yaml
action: ebro.programar_carga
target:
  entity_id: switch.ebro_XXXX_carga_programada
data:
  hora_inicio: "02:00:00"
  duracion: 240        # minutos (mínimo 60: el coche rechaza menos)
  activar: true
```

Útil, por ejemplo, para cargar en las horas más baratas de luz sin tener que encadenar tres
llamadas y confiar en el orden.

**Para parar una carga en curso** usa el botón **«Parar carga»**. El interruptor de carga
programada apagado solo desactiva la programación; no corta una carga ya empezada.

Este coche **no permite arrancar ni parar la carga directamente** (su permiso «Control de Carga»
viene denegado de fábrica), así que «Parar carga» lo consigue imponiendo una programación cuya
ventana ya ha terminado. Funciona, pero tarda unos segundos en surtir efecto.

## Enviar un destino al coche

La acción `ebro.enviar_destino` manda un sitio al coche, que lo muestra **entre sus mensajes**:

```yaml
action: ebro.enviar_destino
target:
  entity_id: device_tracker.ebro_XXXX_ubicacion
data:
  lugar: zone.trabajo        # o latitud y longitud
  nombre: Oficina            # opcional: por defecto, el nombre del lugar o «Destino»
  direccion: Calle Mayor 1   # opcional
```

El destino puede ser una zona, una persona o un rastreador con posición, o unas coordenadas.
No pide PIN ni despierta el coche: solo habla con la nube, y el coche no confirma nada.

Lo que se sabe: la nube lo acepta y, en un S900 PHEV, los destinos aparecieron entre los mensajes
del coche, pero **no al momento**. No se sabe cuánto tardan ni de qué depende (¿de encender el
coche?), ni si desde el mensaje se puede empezar a navegar.

## Avisos del coche

El coche deja algunos avisos en el centro de mensajes de la nube, el mismo que ves en la app oficial.
La entidad **«Avisos del coche»** (tipo `event`) avisa de tres:

| Tipo | Cuándo |
|---|---|
| `anti_theft` | Alarma antirrobo |
| `occupant` | Se han dejado personas o animales dentro |
| `low_12v` | Batería de 12 V baja |

Sirve como disparador de automatizaciones (por ejemplo, para mandarte una notificación). La
integración lee los mensajes después de cada consulta del coche, como mucho una vez cada 5 minutos,
sin despertarlo y sin marcarlos como leídos en la app. Por eso, **con «Actualización automática»
apagada no llega ningún aviso**, y con ella encendida pueden tardar lo que tarde la siguiente
consulta. Solo se publican los de las últimas 6 horas.

Ojo, **ninguno se ha comprobado provocándolo a propósito**. La nube no da códigos y los avisos se
reconocen por su texto en español, así que con Home Assistant en otro idioma podrían no reconocerse.
Tampoco se sabe si «alarma antirrobo activada» significa que ha saltado la alarma o solo que se ha
armado (por lo pocos que hay, parece lo primero).

## Límite de carga

El coche no trae un tope de carga, así que la integración lo hace por su cuenta:

1. Enciende **«Limitar carga al porcentaje»** y elige el **«Límite de carga (%)»**, por ejemplo 80.
2. Mientras carga, la integración vigila la batería y corta la carga al llegar al objetivo.

Ten en cuenta que:

- Necesita **«Actualización automática» encendida** y el intervalo de **«Cargando» mayor que 0**:
  es lo que permite ir mirando la batería. La integración no te deja encender el límite si falta
  alguna de las dos, y te dice cuál; y si quitas una de las dos después, el límite se apaga solo
  — así no te quedas con un interruptor encendido que no está haciendo nada.
- Cerca del objetivo consulta más a menudo para afinar el corte, pero aun así puede pasarse un
  **1–2 %** según lo rápido que esté cargando.

---

## Cuentas secundarias

Si usas una **cuenta secundaria** —una a la que el titular del coche le ha dado acceso— hay una
diferencia que conviene conocer. La integración lo detecta sola y te lo avisa en **Ajustes →
Reparaciones**.

**Funciona con normalidad:** consultar el estado, la batería, la autonomía, la posición, y todos
los comandos — abrir, cerrar, climatización, maletero, ventanillas.

**No funciona:** el coche **no envía avisos por su cuenta** a las cuentas secundarias. Puertas,
cierre y maletero no se actualizan solos.

Es una limitación del servidor de Ebro, no de esta integración: la **app oficial tampoco recibe
esos avisos** con una cuenta secundaria. Lo que hace para parecer instantánea es **preguntar cada
pocos segundos**.

**Para que los estados se actualicen solos**, puedes hacer lo mismo: en las opciones de la
integración, pon un número distinto de 0 en **«Sondeo con el coche parado»**. Cuanto más bajo,
antes se refleja un cambio — y más peticiones se hacen a la nube de Ebro. Ten en cuenta que la app
solo pregunta mientras está abierta en pantalla, y Home Assistant lo haría a todas horas.

**Con la cuenta del titular** no hace falta nada de esto: los avisos llegan solos.

### Una cuenta, un cliente

La nube de Chery solo deja que **un** cliente escuche los avisos del coche de cada cuenta. Si usas la
misma cuenta a la vez en otro sitio (otro Home Assistant, EVbro, un script), se echan el uno al otro
cada pocos segundos. La integración lo detecta, **deja de escuchar** para no machacar el servidor y te
avisa en **Ajustes → Reparaciones**. Las consultas y los mandos siguen funcionando; cuando apagues el
otro cliente, recarga la integración.

---

## Funciones que tu coche no tiene

No todos los coches tienen lo mismo: un S700 no tiene volante calefactado ni asientos traseros
calefactables, por ejemplo. La nube de Ebro dice qué permite **tu** coche, y la integración lo lee al
arrancar y una vez al día (sin despertar el coche):

- los controles de lo que el coche **no** tiene no se crean, y los que se crearan antes de saberlo se
  borran;
- la **calefacción rápida** se manda solo con las partes que tu coche tiene, como hace la app oficial.

Si la nube no contesta, no se oculta nada.

## Otras marcas (experimental)

Omoda / Jaecoo, Chery (Tiggo) y Lepas en Europa usan el **mismo software de nube** que Ebro: el mismo inicio
de sesión, el mismo PIN, los mismos mandos y el mismo canal del coche. Cambian los servidores y unas
constantes, que la integración ya trae. Elige la marca en el primer paso del alta.

**Ojo: no se han probado desde esta integración.** Lo que se sabe:

- **Chery**: un Tiggo 7 PHEV funciona en otro proyecto con estas mismas constantes (lecturas, PIN y
  carga programada); el resto de mandos, sin comprobar. Al dar de alta la cuenta, la integración le
  pregunta a la nube de Chery el canal y el país de tu cuenta, como hace la app.
- **Omoda / Jaecoo**: nada probado contra un coche ni contra su nube.
- **Lepas** (L8 enchufable): nada probado, todavía no se ha conectado ningún Lepas. Su app es la misma
  que la de Chery, con su propio servidor; el resto (canal del coche, mandos) se toma de Chery. Como
  con Chery, el canal y el país de tu cuenta se le preguntan a la nube al darla de alta.

Si lo pruebas, cuéntalo en una *issue*: con lo que funcione y lo que no, se podrá quitar el
«experimental».

---

## Si vienes de una versión anterior

- **«Desempañado del parabrisas» ahora se llama «Parabrisas térmico»**: es lo que hace (la resistencia
  del cristal). Conserva su identificador, así que tus automatizaciones siguen funcionando.
- El desempañado **con aire** es un interruptor nuevo, **«Desempañar parabrisas»**, y el purificador
  ahora es un interruptor, **«Purificador de aire»**. Sustituyen a los sensores «Calefacción del
  parabrisas» y «Purificación de aire», que quedan sin uso: puedes borrarlos desde la página de la
  entidad.
- El purificador y el desempañado **encienden la climatización** (son parte de ella en el coche), con
  la temperatura que tenga puesta el coche; al apagarlos, la climatización sigue encendida.

---

## Tarjeta para el panel (recomendada)

Para una vista completa del coche —imagen del vehículo, autonomías, neumáticos, accesos, clima,
carga y mapa— va muy bien la tarjeta **Vehicle Status Card** de
[@ngocjohn](https://github.com/ngocjohn/vehicle-status-card). Se instala desde **HACS → Frontend →
Repositorios personalizados**, con la categoría *Dashboard*.

En este repositorio tienes una lista para adaptar:
**[`examples/vehicle-status-card.yaml`](examples/vehicle-status-card.yaml)**.

1. Copia su contenido en una tarjeta manual: **Editar panel → Añadir tarjeta → Manual**.
2. **Sustituye `XXXX`** por los **cuatro últimos dígitos del VIN** de tu coche (buscar y reemplazar
   `ebro_XXXX_` por `ebro_1234_`).
3. La **imagen del coche** se elige en la interfaz de la tarjeta; en el YAML aparece marcada como
   `[ENLACE A IMAGEN LOCAL. CONFIGURAR EN GUI DE TARJETA]`. En `examples/` tienes `S900_General.png`
   y `S900_Top.png` (vista cenital, para los neumáticos).

---

## Privacidad

Todo el tráfico va directo entre tu Home Assistant y los servidores de Ebro/Chery, y tus
credenciales no salen de tu instalación.

## Apoyar el proyecto

Si esta integración te resulta útil, puedes apoyar su desarrollo:

[![Ko-fi][kofibadge]][kofi]
[![PayPal][paypalbadge]][paypal]

## Agradecimientos

Basada en el excelente trabajo de
**[omoda9-ha](https://github.com/Caslinovich/omoda9-ha)**, adaptado a la marca **Ebro**. Los
servidores, el certificado del canal y parte de las constantes de Omoda / Jaecoo y Chery vienen de
omoda9-ha y de **chery-ha-integration** (Przemko92), las dos con licencia MIT.

## Licencia

MIT — ver [LICENSE](LICENSE).

<!-- Badges -->
[hacs]: https://github.com/hacs/default
[hacsbadge]: https://img.shields.io/badge/HACS-Default-41BDF5.svg
[releases]: https://github.com/jcortizronda/ebroAuto_homeAssistant/releases
[releasebadge]: https://img.shields.io/github/v/release/jcortizronda/ebroAuto_homeAssistant
[validate]: https://github.com/jcortizronda/ebroAuto_homeAssistant/actions/workflows/validate.yml
[validatebadge]: https://img.shields.io/github/actions/workflow/status/jcortizronda/ebroAuto_homeAssistant/validate.yml?branch=main&label=validate
[licensebadge]: https://img.shields.io/github/license/jcortizronda/ebroAuto_homeAssistant
[stars]: https://github.com/jcortizronda/ebroAuto_homeAssistant/stargazers
[starsbadge]: https://img.shields.io/github/stars/jcortizronda/ebroAuto_homeAssistant?style=flat
[hacsrepo]: https://my.home-assistant.io/redirect/hacs_repository/?owner=jcortizronda&repository=ebroAuto_homeAssistant&category=integration
[hacsrepobadge]: https://my.home-assistant.io/badges/hacs_repository.svg
[configflow]: https://my.home-assistant.io/redirect/config_flow_start/?domain=ebro
[configflowbadge]: https://my.home-assistant.io/badges/config_flow_start.svg
[kofi]: https://ko-fi.com/jcortizronda
[kofibadge]: https://img.shields.io/badge/Ko--fi-Support-FF5E5B?logo=ko-fi&logoColor=white
[paypal]: https://www.paypal.me/jcortizronda/
[paypalbadge]: https://img.shields.io/badge/PayPal-Donate-00457C?logo=paypal&logoColor=white
