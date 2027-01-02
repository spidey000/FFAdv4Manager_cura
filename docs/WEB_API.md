# API web integrada — AD4 Studio

La interfaz se sirve desde **`server/cura_bridge.py`** y reutiliza las rutas del puente **`server/ad4_bridge.py`**, además de `server/manager_tools.py` y `server/current_job.py`. El servidor escucha por defecto en **127.0.0.1:8765**; todas las llamadas del navegador son relativas al mismo origen. Consulta el [README](../README.md) para instalación y la [guía de seguridad](DEPLOY_CLOUDFLARE.md) antes de habilitar acceso remoto.

> La API no es una puerta de acceso pública a la impresora. El modo remoto requiere sesiones válidas de Cloudflare Access; el modo local solo es seguro mientras permanezca limitado a loopback. La demo de GitHub Pages **no proporciona** estas rutas ni ejecuta acciones físicas.

## Slicing — solo en el servidor

| Método | Ruta | Función |
| --- | --- | --- |
| GET | `/api/slice/engine` | Disponibilidad del CuraEngine nativo compatible; 503 cuando no está configurado |
| POST | `/api/slice/jobs` | Acepta STL y ajustes resueltos (`application/vnd.ffadv4-slice`); responde `202` con un `job_id` sin esperar a CuraEngine, o `409` si ya hay otro trabajo |
| GET | `/api/slice/progress?job_id=…` | Estado (`running`, `completed`, `failed`, `cancelled`), fase y porcentaje reportado por CuraEngine, o error si falla |
| GET | `/api/slice/result?job_id=…` | Devuelve G-code, tiempo, filamento y `engine: server` solo después de completar el trabajo |
| POST | `/api/slice/cancel` | Cancela el trabajo activo si el encabezado `X-AD4-Slice-Id` coincide |
| POST | `/api/slice` | Variante síncrona anterior, conservada para clientes antiguos |

El resultado del último trabajo se puede recuperar **del servidor** durante 10 minutos, o hasta que se acepte otro laminado. Cerrar una conexión HTTP no cancela ni reinicia CuraEngine; se puede volver a solicitar el resultado con el mismo identificador. Este plazo no es el de **App → Saved jobs**: esa biblioteca guarda los trabajos completados en el navegador y no tiene endpoints propios. El aviso al recargar y su descarte de 10 segundos tampoco cambian el estado de un trabajo del servidor.

El servidor valida tamaño, tipos, settings, geometría de máquina y límites. El catálogo completo de Cura se admite hasta **1024 ajustes por grupo** y 512 KiB de ajustes JSON. No enviar peticiones arbitrarias de G-code ni usar CuraEngine WASM en el navegador.

### Logs y trazas de slicing e impresión

El servidor guarda eventos JSON Lines en `~/.local/share/ffadv4manager-cura/logs/operations.jsonl` (o en `$AD4_DATA_DIR/logs/operations.jsonl`; si no se define, respeta `$XDG_DATA_HOME`). Conserva hasta cinco archivos de 5 MiB y restringe los permisos del directorio/archivo al usuario del servicio. La misma secuencia aparece en la salida estándar del proceso.

Cada petición de API recibe un `trace_id` en el log y en la cabecera de respuesta `X-Trace-ID`. La interfaz conserva el ID de un slice y lo envía con la posterior subida, de modo que se pueden correlacionar laminado, envío y arranque. Los eventos registran inicio y resultado, duración, código de salida y respuesta resumida de los comandos del gestor, así como tamaño y SHA-256 del modelo y del G-code enviado. No se guardan el STL ni el contenido G-code. Los textos de respuesta se limitan y las URLs se ocultan; no se registran tokens ni credenciales.

Ejemplos de eventos: `slice.started/completed/failed`, `printer.upload.received/confirmed`, `printer.print.start_acknowledged`, `printer.command.completed` y `http.request.completed`. La aceptación del comando de inicio se registra como acuse del comando; no prueba por sí sola que el movimiento físico haya comenzado.

### Consulta desde App

En **App → Server activity → Event log**, selecciona **Category → Printing** y en **Events** añade `printer.schedule.started` (programada) o `printer.print.start_acknowledged` (inicio directo). La hora de la fila se muestra en la zona del navegador; `print_started_at` es la hora UTC del acuse, no de la primera extrusión. Puedes combinar tipos y quitar cada etiqueta con ×. Al cambiar de categoría se reinician los tipos. **Severity** filtra independientemente por gravedad.

El desplegable **App → Server activity** usa dos rutas autenticadas de solo lectura. El navegador envía `X-Requested-With: XMLHttpRequest` para que Cloudflare Access pueda responder con `401` si caduca la sesión. También detecta redirecciones de autenticación sin seguirlas en segundo plano y muestra **Reload to sign in** en lugar de un fallo genérico de red:

| Método | Ruta | Datos |
| --- | --- | --- |
| GET | `/api/observability/summary?hours=24` | Actividad por hora, slices, subidas, errores, latencia p50/p95, último estado conocido de la impresora, memoria del proceso, carga del sistema, espacio libre y tamaño de logs |
| GET | `/api/observability/events?hours=24&level=error&event=slice&trace_id=...&q=...&offset=0&limit=100` | Eventos filtrados y paginados, con severidad calculada |

`hours` se limita a 1–720, `limit` a 1–200 y `offset` a 0–100 000. La consulta lee solo los cinco ficheros rotativos del servidor y como máximo 100 000 líneas; no admite rutas arbitrarias. Las lecturas del propio panel no se registran para evitar realimentación. La exportación de la interfaz descarga la página filtrada que se está mostrando.

`category` admite `printing`, `status`, `files`, `slicing`, `camera`, `system` y `http`. Las peticiones HTTP se separan de las operaciones que generan. `event_type` se puede repetir para seleccionar varios nombres exactos (O); `event` sigue aceptando una subcadena. `event_types` devuelve los nombres del intervalo y la categoría antes de paginar o aplicar los demás filtros.

## Estado y conectividad de impresora

| Método | Ruta | Función |
| --- | --- | --- |
| GET | `/api/printer/session` | Estado y selección de conexión actuales |
| GET | `/api/printer/status` | Estado y temperaturas. Durante la impresión, `has_print_source` indica si hay código local para el seguimiento por Z; `print_started_at` y `elapsed_seconds` aparecen si se conoce el inicio. |
| POST | `/api/printer/discover` | Detecta y verifica Adventurer 4 por TCP en la LAN del servidor, sin cambiar la selección |
| GET | `/api/printer/files` | Listado de archivos; `?details=1` agrega metadatos disponibles |
| GET | `/api/printer/profiles` | Perfiles de conexión |
| GET | `/api/printer/diagnostics?kind=…` | `doctor`: diagnóstico; `info`: identidad; `position`: coordenadas M114 |
| POST | `/api/printer/selection` | Selecciona un perfil existente o comprueba y guarda una Adventurer 4 descubierta |
| POST | `/api/printer/profiles` | Añade un perfil |
| POST | `/api/printer/profiles/delete` | Elimina un perfil |

### Descubrimiento y guardado de la conexión

`POST /api/printer/discover` requiere un cuerpo JSON `{}`. El servidor Linux
usa `iproute2` para identificar sus redes IPv4 privadas directamente conectadas
y comprueba TCP `8899` en un máximo total de 4096 direcciones. No acepta una
IP, rango o puerto como entrada. Devuelve una lista de equipos que se
identifican como Adventurer 4 con `M115`, o `[]` si no encuentra ninguno:

```json
[{"name":"Workshop","ip":"192.168.1.50","port":8899}]
```

El descubrimiento no escribe la configuración. La web envía
`{"host":"192.168.1.50"}` a `POST /api/printer/selection` cuando hay una
sola coincidencia o tras la elección del usuario si hay varias. El servidor
solo admite una IP del último descubrimiento, vuelve a consultar el modelo y
guarda `host` y `port` en la configuración persistente del servicio antes
de cambiar la selección en memoria. Si la comprobación o el guardado fallan,
no activa esa dirección. `{"profile":"Workshop"}` selecciona en memoria un
perfil guardado; no modifica la impresora predeterminada.

Una segunda búsqueda simultánea recibe `503` sin ponerse en cola. Si el
servidor no puede identificar una LAN compatible, responde con un error. Una
lista vacía no distingue entre una impresora apagada, aislada o no compatible.
El comando de terminal [`ffadv4manager discover`](CLI.md#discover) usa UDP y no
llama a esta API.

### Lecturas de estado

El estado incluye `connection_status` (`online`, `partial` o `unavailable`),
`status_available`, `ready_to_print`, `status_errors`, `observed_at` y
`cached_for_ms`, `sample_age_ms`, `refreshing` y `stale`. Un M27 válido sin MachineStatus se representa como respuesta
parcial, nunca como permiso de impresión. Una consulta fallida devuelve 200 con
estado no disponible y su error; no demuestra que la impresora esté desconectada.
`/status` responde inmediatamente con la última muestra y puede iniciar una
actualización en segundo plano. Solo hay una lectura en curso por conexión y
como máximo dos muestreadores en total, sin cola. Una muestra correcta puede
renovarse tras 3 s; los fallos esperan 15 s antes de otro intento. Si la muestra
supera 15 s se marca obsoleta y no puede declarar READY. `refreshing` permite
mostrar la actualización pendiente sin fingir disponibilidad. El envío comprueba
de nuevo READY/IDLE bajo bloqueo, sin utilizar esa caché.

Los listados de archivos se comparten durante 30 s. La cabecera autenticada
`X-AD4-Refresh: 1` omite esa caché o solicita una muestra de estado nueva, sin
crear otra lectura si ya existe una en curso. Las lecturas duplicadas de archivos
o trabajo actual sin capacidad disponible devuelven 503 y `retry_after_ms`;
una segunda transacción de impresora devuelve 409 y `outcome: not_started`.
Ninguna de estas peticiones se deja esperando en una cola ni se reintenta sola.

## Archivos y acciones

| Método | Ruta | Función |
| --- | --- | --- |
| POST | `/api/printer/jobs?name=...&start=...` | Subida de G-code (`text/plain`); admite `schedule_at` |
| POST | `/api/printer/upload?name=...&start=...` | Subida de G-code o GX (`application/octet-stream`, límite 100 MiB); admite `schedule_at` |
| POST | `/api/printer/actions` | Acciones permitidas: `print`, `pause`, `resume`, `cancel`, `fan_on`, `fan_off`, `chamber_fan_on`, `chamber_fan_off`, `light_on`, `light_off` |
| POST | `/api/printer/files/download` | Descarga binaria del archivo original de la impresora; requiere `{"file":"/data/name.gx"}` |
| POST | `/api/printer/files/open` | Con el mismo cuerpo que `download`, descarga y valida el GX/G-code, lo retiene y devuelve `{"file","text","source"}` para revisar capas |
| POST | `/api/printer/files/delete` | Borrado autenticado y confirmado; requiere `{"file":"/data/name.gx","confirm":true}` y READY/IDLE |
| GET | `/api/printer/tools/preview?file=...` | Miniatura BMP obtenida mediante M662, no el contenido completo del G-code |
| GET | `/api/printer/tools/raw` | Respuesta textual de listado M661 |
| POST | `/api/printer/tools/inspect?name=...` | Inspección local de archivo recibido |
| POST | `/api/printer/tools/convert?name=...` | Conversión validada de G-code recibido a GX descargable |
| POST | `/api/printer/tools/gx-name` | Vista previa local del nombre GX; no requiere una impresora |
| POST | `/api/printer/tools/rename` | Cambia nombre de impresora (requiere confirmación de firmware) |

`files/download`, `files/open` y `files/delete` usan los comandos CLI
`files download`/`files delete` y comprueban que el archivo está en el listado
actual. `download` y `open` exigen un estado de impresora conocido y se pueden
usar durante una impresión confirmada. La descarga recibe el archivo mediante
un receptor HTTP de un solo uso en la LAN del servidor (puerto TCP 8766 por
defecto, configurable con `AD4_FILE_CALLBACK_PORT`); no devuelve una copia
retenida ni una miniatura. `delete` exige READY/IDLE y confirmación explícita,
y comprueba que M661 ya no lista el nombre. La UI usa `files/open` al pulsar
**View** y `files/delete` con la X roja de cada fila. Estas operaciones no se
reintentan automáticamente; un 502 incluye `stage`, `outcome` y `retry_safe`.

`jobs`, `upload` y `tools/convert` aceptan `gx_tags` con etiquetas únicas
separadas por comas en el orden deseado (por ejemplo, `model,material,layer`).
`tools/gx-name` recibe JSON `{"tags":"model,layer","name":"part.gcode","header":";Layer height: 0.2\n"}`;
omitir `name` y `header` usa un cubo laminado de ejemplo. Devuelve `{"name":"part_0.20mm.gx"}`.
La conversión devuelve el nombre final en `Content-Disposition`. Si se vuelve
a subir un GX con `gx_tags`, conserva el nombre recibido (normalizado).
La vista previa y la conversión local no contactan con la impresora.

`start=true` autoriza inicio físico; `start=false` no debe mandar M23/M24. Una subida exitosa confirma listado de nombre en la impresora, **no** una comparación byte a byte con su almacenamiento ni la seguridad del movimiento real. La validación térmica se repite en servidor, al margen de la interfaz. Los errores y los trabajos activos se gestionan de forma conservadora.

### Impresión programada

Opcionalmente, `jobs` y `upload` aceptan `schedule_at`: una fecha ISO-8601
con zona horaria, posterior a la hora del servidor y a no más de 366 días.
La combinación con `start=true` o `timelapse=true` se rechaza con `422`.
El archivo se transfiere en ese momento y la respuesta incluye
`started: false` y el objeto `scheduled`. Si la subida termina pero no se
puede guardar la programación, el servidor devuelve `502` con `remote_path`,
`started: false` y `scheduled: null`: el archivo ya está en la impresora.

Solo se admite una impresión programada. Mientras esté pendiente, se rechazan
con `409` otras subidas, `actions` con `action=print`, el cambio de selección,
la modificación o eliminación del perfil reservado y el borrado del archivo
reservado. Al vencer, el ejecutor usa la dirección y el puerto TCP guardados
al subir el archivo y comprueba READY/IDLE y el listado M661 antes del inicio.
Si no puede iniciarla o si han pasado más de cinco minutos, retira la
programación, sin reintentar el inicio, y registra `Scheduled print failed`;
un inicio reconocido registra `Scheduled print started`.

`GET /api/printer/schedule` devuelve `scheduled` (o `null`), `notifications`
(hasta 40), `unread` y `server_time`. El trabajo incluye `id`, `name`,
`remote_path`, `due_at`, `created_at` y `selection` (`profile`, `host`, `port`
para trabajos creados por la API). Las fechas de la respuesta se expresan en UTC.
`POST /api/printer/schedule` recibe un objeto JSON con `action`:

| Acción | Parámetros | Efecto |
| --- | --- | --- |
| `cancel` | `id` recomendado | Retira la programación sin borrar el archivo remoto; devuelve también el trabajo retirado en `canceled` |
| `reschedule` | `id`, `due_at` | Cambia la hora del trabajo indicado; no vuelve a subir el archivo |
| `mark_read` | `id` opcional | Marca como leído un aviso o todos si se omite `id` |
| `dismiss` | `id` | Elimina un aviso |
| `clear` | — | Elimina todos los avisos |

Las operaciones devuelven el mismo estado que `GET`. Cancelar o reprogramar
un trabajo que ya no existe o cuyo `id` no coincide devuelve `409`; una nueva
hora no válida devuelve `422`. Los avisos se muestran en **App → Notifications**.

El estado persiste en `print-schedule.json` dentro del directorio de datos de
AD4 Studio. El servidor y [`ffadv4manager schedule run`](CLI.md#schedule-run)
comparten el bloqueo de ejecución. Puedes ejecutar el comando desde cron o
systemd para cubrir los periodos en que el servidor web está parado.

### Errores de transferencia e inicio

Un 502 por fallo en el comando de transferencia o inicio incluye `stage`,
`outcome` y `retry_safe`.
Si la fase es `preflight`, no se ha iniciado la transferencia. Si falla durante
`upload_and_verify` o `print_start`, `outcome: "unknown"` y `retry_safe: false`
obligan a comprobar el archivo/trabajo en la impresora antes de repetir. No hay
reenvíos automáticos; los detalles quedan en las trazas y el journal del servicio.

Para asociar captura automática a un inicio de impresión pueden utilizarse `timelapse=true` y `timelapse_mode=interval|layer` en las rutas de subida con `start=true`; `actions` también permite esas opciones al arrancar un archivo almacenado. Un fallo posterior al inicio físico se señala con `timelapse_error` en vez de fingir que no se inició la impresión.

## Confirmación previa y estimación de vídeo

Antes de «Enviar» o «Enviar e imprimir» se muestra un resumen de los
datos realmente disponibles: nombre, impresora, material, temperaturas,
altura y número de capas, velocidad, soportes, adhesión, filamento,
tiempo estimado y tamaño del G-code. Se consulta el estado de la
impresora y la sesión de grabación cada 5 segundos mientras el cuadro
permanece abierto. Si la impresora no está disponible, está ocupada
o el archivo laminado deja de estar vigente, se bloquea el envío.
La validación térmica del servidor sigue siendo obligatoria.

En un inicio de impresión puede activarse la grabación automática
por altura Z estimada mediante M114 o por intervalo temporal. La interfaz
ofrece intervalo fotográfico (5, 10, 15, 30 o 60 segundos) y FPS del
MP4 (5, 10, 15, 20, 24 o 30), y actualiza instantáneamente el cálculo:

- Modo por capas: fotogramas ≈ capas identificadas en el G-code.
- Modo por tiempo: fotogramas ≈ techo(tiempo estimado / intervalo).
- Duración estimada del vídeo = fotogramas estimados / FPS.

**No es una duración garantizada:** pausas, duración real distinta,
fotogramas perdidos o saltos en las medidas M114 pueden alterarla.
Si faltan capas o tiempo fiable, se indica «no disponible» y no se
inventan resultados. La opción «Solo enviar» no inicia una captura;
puede activarse cuando se lance el archivo almacenado.

Las rutas de subida admiten con `start=true` los parámetros opcionales
`timelapse=true|false`, `timelapse_mode=layer|interval`,
`timelapse_interval` (entero de 2 a 300 segundos) y
`timelapse_fps` (entero de 1 a 60). El cuerpo JSON de
`POST /api/printer/actions` con `action=print` admite las mismas claves.
La captura manual de `POST /api/printer/timelapse` admite `fps` e `interval`.
Todos los timelapses guardan fotogramas solo si M114 informa **Y = 0 ±1 mm** antes y después del JPEG (origen centrado de la Adventurer 4). Si falta Y o se sale de la tolerancia se omite la foto; en modo por capa se espera una oportunidad en la misma capa. En modo por intervalo, el intervalo es una separación mínima: si la cama no está centrada cuando vence, se reintenta cada dos segundos. No se envían órdenes de movimiento. M114 no está sincronizado con el obturador.
Cada sesión guarda las opciones elegidas y el servidor utiliza
sus FPS al codificar o recuperar el MP4; las sesiones antiguas sin dato
de FPS usan 10 por compatibilidad.

## Cámara, timelapses y seguimiento

| Método | Ruta | Función |
| --- | --- | --- |
| GET | `/api/printer/camera` | JPEG de la cámara |
| GET | `/api/printer/camera/live` | Stream MJPEG con control de ciclo de vida |
| GET / POST | `/api/printer/timelapse` | Estado; iniciar o detener la captura |
| GET | `/api/printer/timelapses` | Galería de sesiones persistentes |
| GET | `/api/printer/timelapses/frame?id=...&index=...` | Fotograma concreto |
| GET | `/api/printer/timelapses/video?id=...` | Reproducción del MP4 |
| GET | `/api/printer/timelapses/download?id=...` | Descarga del MP4 |
| POST | `/api/printer/timelapses/delete` | Elimina una sesión finalizada |
| GET | `/api/printer/current-job` | Estado del trabajo actual, origen de G-code, M114 y capa estimada |
| GET | `/api/printer/current-job/toolpath` | Geometría por capas cuando hay fuente fiable |
| POST | `/api/printer/current-job/associate` | Asociar explícitamente archivo de usuario al nombre remoto activo |
| POST | `/api/printer/current-job/fetch` | Descarga el GX/G-code del trabajo activo mediante `files download` (o `AD4_JOB_DOWNLOAD_ARGV`) y lo asocia al trabajo |

M661 y M662 no descargan el archivo completo. La integración usa el mecanismo
`M28`/`M29` descubierto en la Adventurer 4, a través de
`ffadv4manager files download`; el adaptador externo opcional
`AD4_JOB_DOWNLOAD_ARGV` sigue disponible para un transporte alternativo. La UI
descarga automáticamente la fuente cuando hay un trabajo activo sin G-code
retenido y representa el toolpath resultante; también puede reintentarse con
**Fetch printer file**. Si la impresora o la descarga fallan, el motivo se
muestra en la vista sin inventar capas. La capa se estima con alturas
depositadas y M114; no representa la instrucción exacta en ejecución.

## Configuración, monitorización y avisos

| Método | Ruta | Función |
| --- | --- | --- |
| GET / POST | `/api/printer/tools/config` | Leer, guardar o restablecer defaults persistentes de conexión |
| GET / POST | `/api/printer/tools/profile` | Consultar, crear o editar un perfil |
| GET | `/api/printer/tools/telemetry` | Estado e historial reciente de monitor |
| POST | `/api/printer/tools/monitor` | Iniciar/parar monitorización acotada |
| GET | `/api/printer/tools/log` | Descarga JSONL del monitor |
| POST | `/api/printer/tools/wait` | Esperar estado o temperatura de cama con límite de tiempo |
| POST | `/api/printer/notifications` | Iniciar/parar notificaciones Linux vía `notify-send` |
| GET / POST | `/api/printer/schedule` | Consultar o gestionar la impresión programada y sus notificaciones |

Los nombres de las acciones son allowlists, no ejecución de comandos arbitrarios. La monitorización/espera está limitada a una hora y se descartan valores de configuración no admitidos. Los controles urgentes de pausa/reanudar/cancelar se atienden sin mantener bloqueada la operación completa de transferencia o codificación.

## Seguridad e integración

- Todas las rutas `/api/` requieren pasar los controles de sesión/origen; las escrituras hacen comprobaciones adicionales. En modo remoto se verifica JWT/issuer/audience y demás requisitos de Access.
- No admitir rutas arbitrarias del sistema de archivos, proxies genéricos, URLs de cámara abiertas al usuario, texto libre que se convierta en shell o comandos FlashForge arbitrarios.
- Limitar tamaños de archivos y respuestas; proteger los workers persistentes; cerrar conexiones de cámara y renderer cuando se abandona la vista.
- Probar con `tests/server`, `tests/integration`, `tests/ui/printer_manager_browser.py` y `tests/ui/live_job_browser.py` usando transporte simulado. La impresión física no está cubierta por esas pruebas.

**Referencia de implementación:** para los formatos exactos de solicitudes/respuestas y códigos de error consulta `server/cura_bridge.py`, `server/ad4_bridge.py`, `server/manager_tools.py` y `server/current_job.py`: sus contratos y validaciones prevalecen sobre ejemplos incompletos de esta guía.


### Runtime build versions

`GET /api/version` (authenticated, read-only, no printer connection required)
returns the **running backend** build, for example:

```json
{"version":"0.2.0","revision":"abc12345"}
```

`version` is the Python package version from `pyproject.toml` / installed
package metadata; `revision` is the running backend Git commit prefix, or
`null` if the deployed source is not a Git checkout. In packaged deployments,
`AD4_BACKEND_REVISION` may explicitly supply the build commit.

The UI has a separately maintained `VERSION_UI` in
`overlays/mosaic/public/ad4-v3.js`. `scripts/prepare_mosaic.py` embeds the
frontend checkout revision at **build time**. The bottom-right viewer overlay
shows both running versions, with `API offline` on connection failures and
`API —` on the static GitHub Pages preview. A new commit changes the build
revision automatically; bump the UI semantic version deliberately on UI releases.
