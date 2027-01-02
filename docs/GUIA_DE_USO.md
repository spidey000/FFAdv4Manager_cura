# AD4 Studio: guía de uso

AD4 Studio es una aplicación web para la **FlashForge Adventurer 4**. Su objetivo es reunir en un mismo sitio lo que normalmente harías en varias herramientas: colocar una pieza en la cama virtual, elegir cómo se imprimirá, revisar las capas, enviar el archivo y vigilar la impresión. Está pensado para este modelo de impresora, no como gestor universal de impresoras 3D.

## Elige cómo empezar

| Quieres… | Usa… |
| --- | --- |
| Conocer la interfaz sin instalar nada | La [demo pública](https://spidey000.github.io/FFAdv4Manager_cura/). Puedes abrir un modelo o usar **3DBenchy**, moverlo y explorar los ajustes. El G-code de ejemplo es solo visual: la demo no lamina, no se conecta a tu red y no imprime. |
| Preparar y laminar sin tener la impresora conectada | La [instalación en Linux](../README.md#instalación-en-linux). El servidor puede generar y exportar G-code aunque la impresora esté apagada. |
| Enviar archivos, ver la cámara o controlar la impresora | La instalación Linux y una Adventurer 4 encendida y accesible por la red local del servidor. Abre `http://127.0.0.1:8765/` en el propio servidor, o la URL [protegida](DEPLOY_CLOUDFLARE.md) que te dé su administrador. |

Durante la carga aparece un aviso discreto en el visor, sin bloquear la página completa. **App** y **Printer** siguen accesibles; la importación de modelos y los ajustes se habilitan cuando termina de preparar el editor.

## Qué hace cada pestaña

| Pestaña | Para qué sirve |
| --- | --- |
| **Preview** | Abrir STL/3MF, organizar varias piezas y seleccionar cuál mover, girar o escalar antes de laminar. |
| **Print** | Ajustar el proceso: altura de capa, paredes, relleno, velocidad, soportes y adhesión, entre otros. |
| **Filament** | Elegir un preset de material y revisar las temperaturas y otros ajustes del filamento. |
| **Printer** | Conectar la impresora, consultar el trabajo actual, ver la cámara y acceder a archivos, timelapses y diagnósticos. |
| **App** | Abrir **Saved jobs**, importar o exportar presets, leer **Notifications** y consultar **Server activity** para diagnosticar fallos. |

En el visor, **File** vuelve al editor de modelos, **Models** abre la lista de piezas de la cama y **Layers** abre las trayectorias del laminado. **Print** en la barra superior abre los ajustes: no inicia una impresión.

**Print** y **Filament** abren en **Basic** con los controles habituales.
**Advanced** añade los ajustes de proceso y material. **Expert** incluye los
valores calculados y muestra como **Inactive** los que no se aplican.
**All** y la búsqueda abarcan todas las categorías del nivel seleccionado.
Consulta el [mapa de ajustes por nivel](MAPA_AJUSTES_CURA.md).

En los interruptores, el verde indica activado y el rojo atenuado indica
desactivado. La posición del mando también distingue ambos estados.

## 1. Encuentra la impresora (opcional para laminar)

1. Enciende la Adventurer 4. Conéctala por Wi‑Fi a una red desde la que el servidor Linux pueda alcanzarla. El servidor puede estar conectado por cable si comparte esa red.
2. En **Printer**, abre la cabecera de estado y pulsa **Discover**. Si encuentra una sola Adventurer 4, la selecciona y guarda la IP como predeterminada. Si encuentra varias, elige la tuya por nombre e IP.
3. Comprueba el estado en **Printer**. La selección indica a qué máquina se enviarán las solicitudes; la lectura de estado confirma si responde en ese momento.

El router puede asignar otra IP al reiniciar la impresora. En ese caso vuelve a pulsar **Discover**; no hay búsqueda en segundo plano. La búsqueda se hace desde el servidor, no desde el móvil ni desde Internet: comprueba el puerto TCP `8899` en las redes IPv4 privadas directamente conectadas y consulta la identidad que reporta cada equipo (`M115`). Un puerto abierto o el nombre que alguien le haya puesto no bastan. El servidor vuelve a comprobar el modelo antes de guardar. La búsqueda no mueve la impresora, no la calienta y no inicia trabajos.

Si no aparece, revisa que no esté en una red de invitados con aislamiento entre dispositivos y que el equipo Linux tenga `iproute2`. La búsqueda admite hasta 4096 direcciones, no atraviesa otras subredes ni busca en IPv6. Si ya sabes la IP, usa **Printer → Diagnostics → Connections** para crear o editar un perfil de conexión. Una reserva DHCP en el router evita tener que repetir el descubrimiento cuando cambia la IP. Si buscas desde terminal, [el comando `discover` usa otro método](CLI.md#discover).

## 2. Prepara el modelo y genera las capas

1. En **Preview → Open model**, carga un **STL** o **3MF**. El modelo describe la forma, no las instrucciones de impresión. Coloca cada pieza dentro de la plataforma. **Move**, **Rotate** y **Scale** abren los controles debajo de la columna izquierda del visor. En **Scale**, el interruptor **mm / %** cambia la unidad sin modificar el tamaño: **100 %** es el tamaño original. Usa **Models** para seleccionar una pieza si hay varias. Los avisos del visor aparecen en la esquina inferior izquierda.
2. Revisa **Print** y **Filament**. Debajo de **Profiles & filters** verás los valores actuales de capa, paredes, relleno, velocidad, temperaturas y soportes, separados por ` ; `. El resumen sigue visible con el desplegable cerrado. La configuración de partida es para Adventurer 4 (220 × 200 × 250 mm y boquilla de 0,4 mm); **Artillery PLA Basic** es el material inicial. Comprueba el material y revisa también la adhesión.
3. Vuelve a **Preview** y pulsa **Slice model** (antes **Generate toolpath**). También puedes hacerlo desde **Layers** si todavía no hay capas. Laminar significa dividir el modelo en capas y calcular la ruta de la boquilla. **CuraEngine** lo hace en Linux y devuelve **G-code**, es decir, las instrucciones del trabajo, con estimaciones de tiempo y filamento. Laminar no envía nada a la impresora.
4. Cuando el nuevo laminado termina correctamente, se abre **Layers** de forma automática. Recorre el rango de capas y revisa soportes, paredes y relleno. **Print info** muestra el tiempo, el filamento y los costes estimados. Si cambias la geometría o los ajustes de laminado, vuelve a laminar. Cambiar solo el precio no requiere volver a laminar.

Si el botón queda deshabilitado, revisa si falta un modelo, hay piezas fuera de la cama o se solapan. Puedes corregirlas sin perder el trabajo. Si el problema es el motor, comprueba su disponibilidad en `/api/slice/engine` en el mismo sitio donde abriste la app. Más detalles: [avisos del visor](VIEWER_ERROR_CODES.md).

### Ajustes que dependen de otros valores

En **Print → Support**, activa **Generate Support**. Con soporte normal, zigzag
y ancho de línea de 0,4 mm, cambia **Support Density** del 15 % al 30 %.
En **Expert** puedes ver cómo **Support Line Distance** pasa de 2,6667 a
1,3333 mm. El cálculo funciona en los tres niveles. La distancia
de la primera capa hereda este cambio. Al 0 % la separación automática vale
cero. La interfaz de contacto del soporte tiene su propia densidad. El patrón
y el ancho de línea también intervienen en el cálculo.

Debajo del nombre de cada ajuste se indica de dónde viene el valor.

- **Auto** sigue una fórmula de Cura. Pulsa el nombre o la ayuda para ver la
  fórmula y cuándo se aplica.
- **Manual** conserva lo que escribiste aunque cambies un ajuste del que
  depende. Pulsa **↺** para quitar esa edición.
- **Profile** procede del perfil. Si el perfil guardado fija una distancia y
  quieres recuperar su fórmula, pulsa **↺** en esa distancia. Si además habías
  hecho una edición manual, la primera pulsación recupera el valor del perfil
  y la segunda recupera la herencia. Esto solo cambia la sesión actual.
- **Default** es el valor de partida de la definición. **Fixed** identifica
  parámetros de la máquina como el diámetro de filamento de 1,75 mm.

El perfil de partida fija la temperatura de boquilla en 210 °C para la
primera capa y 205 °C para las siguientes. Si quieres que la primera siga
la temperatura normal, abre la ayuda del ajuste de primera capa y elige
**Use Cura formula**. Esta opción también está disponible para las
temperaturas de cama, la velocidad de primera capa y la del ventilador.
Puedes guardar la elección en un perfil y revertirla con **↺**.

**Save process** guarda los ajustes de proceso y **Save material** los de
material, incluida la ventilación aunque aparezca en **Speed**. Desde ambas
pantallas puedes restablecer cada grupo por separado con **Reset process**
o **Reset material**. Solo se guardan las elecciones explícitas. Al seleccionar
otro perfil de proceso se sustituyen las ediciones de proceso y se conservan
las de material y ventilación. Si quieres mantener tus cambios, guárdalos
antes de cambiar de perfil. Con **Profiles & filters → Manage custom presets
→ Update selected** puedes actualizar uno existente.

Si tienes perfiles antiguos, abre **Review legacy profiles** en ese mismo
menú. Revisa las casillas antes de importar. Deja marcados los valores que
quieres fijar y desmarca los que deban recalcularse. El navegador conserva
los originales de la versión anterior. La importación sustituye la biblioteca
actual, que puedes exportar antes en **App → Export presets**.

Un aviso de rango recomendado permite laminar. Una entrada incompleta o un
límite obligatorio incumplido requiere corregir el campo o pulsar **↺**.
Después de cambiar ajustes o perfiles, vuelve a laminar para actualizar las
trayectorias. La altura normal y la inicial deben ser inferiores a 0,40 mm.
**Print Speed** avisa si hay velocidades específicas fijadas. Revisa también
los valores calculados en **Expert**: el límite es 65 mm/s para impresión,
100 mm/s para desplazamientos y 1200 mm/s² para aceleración. Por ejemplo,
bajar la velocidad de impresión puede aumentar la de viaje inicial. Si se
supera un límite, corrige el valor antes de laminar; no se recorta en silencio.

La web envía la escena como una única malla, así que las piezas se imprimen
juntas por capas, sin orden manual por objeto. Si marcas toda la
escena como modificador y no quedan capas imprimibles, revisa esa opción.

### Configurar el coste de impresión

En **App → Print costs**, indica la moneda (por ejemplo, `EUR`), el precio y el peso **neto** de la bobina en gramos —sin el carrete— y la tarifa de electricidad por **kWh**. Pulsa **Save print costs**. Los valores se guardan en este navegador; deja en blanco los precios que no conozcas. Un precio de cero se calcula como gratuito.

- **Filamento:** masa estimada × precio de la bobina ÷ peso neto. La masa se calcula a partir de la longitud que devuelve CuraEngine, 1,75 mm de diámetro y la densidad del perfil si está disponible; si no, se usa un valor de referencia para PLA (1,24 g/cm³).
- **Electricidad:** tiempo estimado × potencia en kW × tarifa por kWh. El [manual de Flashforge, página 6](https://en.fss.flashforge.com/10000/software/635e457a8071d9ccc1c37d1371145d02.pdf#page=6) indica una fuente nominal de **320 W** para la Adventurer 4. Es una referencia de cálculo, no el consumo medio medido. Sustitúyela por el promedio que dé un medidor durante una impresión representativa si quieres afinar el cálculo. La estimación no añade un periodo de calentamiento o reposo al tiempo reportado por CuraEngine.

## 3. Recupera un trabajo sin cargarlo a la fuerza

Al terminar de laminar, la aplicación intenta guardar en el navegador una copia del trabajo con su modelo, ajustes y G-code. Al abrir o recargar la página con el editor vacío, si existe un trabajo con modelo, aparece **Restore previous model?**. Se ofrece el trabajo seleccionado si tiene modelo; en otro caso, el más reciente que lo tenga.

- **Accept** intenta recuperar el modelo, sus ajustes y las capas. La app solo habilita el resultado original para las acciones normales si la geometría y los ajustes vuelven a coincidir con los que generaron el archivo.
- **Discard** o esperar **10 segundos** deja vacío el editor de esa página y conserva el trabajo. El aviso vuelve a ofrecerlo al recargar si todavía hay un modelo guardado.
- **App → Saved jobs** empieza plegado para que la lista no ocupe espacio. El contador sigue visible. Abre el desplegable para buscar un trabajo por nombre. **Restore** lo recupera en el editor, **View layers** permite revisarlo sin imprimir, **Download G-code** baja el archivo y **Delete** elimina la copia de la biblioteca. Sustituir un modelo que ya está abierto requiere confirmación.

La biblioteca pertenece a ese navegador, perfil y sitio; no se sincroniza con otros dispositivos ni con la memoria de la impresora. Conserva hasta 20 trabajos, 250 MB en total y durante un máximo de siete días; el navegador puede liberarlos antes. Un modelo que solo has abierto, sin terminar un laminado, no se guarda por este flujo. Una entrada con solo G-code se puede ver o descargar, pero no restaura el modelo ni provoca el aviso por sí sola. Guarda el STL/3MF original y exporta el resultado si los necesitas conservar.

## 4. Exporta, envía o imprime

| Acción | Resultado |
| --- | --- |
| **Download GX** | Descarga el archivo para Adventurer 4 con miniatura y metadatos. Lo puedes copiar a una memoria USB sin conectar la impresora al servidor. |
| **Flecha junto a Download GX → Download G-code** | Descarga el G-code en texto. No usa la impresora. |
| **Send only** | Sube el archivo al almacenamiento de la Adventurer 4 sin solicitar el inicio. El servidor prepara el formato **GX** que espera la impresora. La flecha junto al botón abre **Send and schedule**. |
| **Send and schedule** | Sube el GX ahora y programa el inicio para un día y hora locales. Solo puede haber una impresión programada. |
| **Send + print** | Tras la revisión y confirmación, sube el archivo y solicita iniciar la impresión en la máquina seleccionada. |
| **Printer → Files** | Lista archivos de la impresora. En la sección de carga puedes inspeccionar un GX/G-code propio o convertir G-code a GX. **View** descarga el GX/G-code de la impresora y abre la pantalla de capas para revisar el laminado; la copia descargada queda disponible para el visor. La **X roja** de cada fila borra ese archivo de la memoria de la impresora tras confirmarlo; la impresora debe estar READY o IDLE. **Print stored file** es una acción separada. |

**App → GX job files** permite añadir, quitar y ordenar etiquetas del nombre: modelo, material, altura de capa, tiempo, filamento y otros datos del perfil. La vista previa muestra el nombre del laminado activo o, si todavía no has laminado, el de un cubo de ejemplo. Puedes dejar solo **Model name** o conservar el orden inicial (**tiempo, filamento y modelo**). La misma preferencia se aplica al descargar y al enviar GX. En esa sección también puedes anotar la boquilla instalada para recibir un aviso si no coincide con la del archivo; no cambia el perfil de laminado.

Antes de confirmar un inicio, comprueba la impresora destinataria, el estado, el material, las temperaturas y que la cama física esté libre y preparada. Supervisa el arranque. Un mensaje de aceptación del comando no sustituye la comprobación física.

### Programar una impresión

En **Layers**, abre la flecha de **Send only** y elige **Send and schedule**. El
cuadro muestra el archivo y la zona horaria del navegador. Introduce la fecha
como `DD/MM/AAAA` (también se acepta `DDMMAAAA`), elige la hora local y
confirma el envío. La impresora debe estar READY o IDLE: el GX se sube
en ese momento, sin iniciar la impresión ni activar un timelapse. AD4 Studio
guarda la dirección y el puerto de esa impresora para el inicio posterior.

Mientras haya una impresión programada, un reloj ámbar identifica **Printer**
y las acciones de envío e inicio bloqueadas. AD4 Studio impide cambiar la
conexión seleccionada o borrar el archivo reservado. En **Printer → Overview**,
**Scheduled print** muestra el archivo, la fecha y la hora y las opciones
**Reschedule** y **Cancel schedule**. Puedes cambiar la fecha en el mismo
formato y la hora sin volver a subir el GX.
Cancelar libera la reserva y no borra el archivo de la impresora.

A la hora prevista, se comprueba de nuevo que la impresora esté READY o IDLE y
que el archivo siga en el listado. Si no se puede iniciar, o si han pasado más
de cinco minutos desde la hora fijada, se retira la programación sin
reintentar el inicio y queda un aviso en **App → Notifications**. Al volver a
la interfaz, los errores no leídos muestran un aviso y un contador en **App**.
Puedes marcar los avisos como leídos o borrarlos desde ese panel.

Puedes cerrar el navegador: el servidor se encarga de iniciar el trabajo a
la hora prevista. Si quieres que también pueda ejecutarse con el servidor web
parado, configura [cron](DEPLOY_CLOUDFLARE.md#programación-por-cron) con
[`ffadv4manager schedule run`](CLI.md#schedule-run), el mismo usuario, la misma
configuración y el mismo directorio de datos que usa el servicio.

## 5. Sigue la impresión

- **Printer → Overview** muestra el trabajo actual, el progreso, la temperatura y, si está disponible, la cámara. Puedes pausar, reanudar, cancelar y controlar en la misma fila el ventilador de capa y el ventilador de caja, con **On/Off** para cada uno; la fila siguiente controla la luz del extrusor con **On/Off**. Son acciones sobre la máquina real.
- **Camera** y **Toolpath** en la vista actual tienen interruptores independientes. **Take snapshot** muestra una foto fija y deja **Camera** encendido mientras la foto está visible. Apágalo para ocultar la foto y vuelve a encenderlo para regresar al vídeo. Si el trabajo activo no tiene un G-code retenido, **Toolpath** descarga automáticamente el GX/G-code de la impresora y representa la trayectoria; si la descarga falla, el motivo aparece en esa misma vista. La capa se estima a partir de la altura de la boquilla, no de la instrucción exacta que está ejecutando la impresora.
- **Printer → Timelapses** permite grabar la cámara, consultar la galería y visualizar o descargar los MP4. Puedes iniciar una captura manual o configurarla al arrancar una impresión, por tiempo o por capa estimada cuando haya datos. La captura no mueve la máquina: omite fotogramas cuando no puede comprobar que la cama está centrada.
- **Printer → Diagnostics** reúne perfiles de conexión, comprobaciones de red, identidad y posición, así como herramientas de historial, alertas y espera por temperatura o estado.

## 6. Consulta la actividad del servidor

Despliega **App → Server activity**. **Server overview** resume los contadores del periodo, y **Events over time** muestra el volumen de entradas por intervalo. En **Event log** puedes filtrar por severidad, evento, texto o ID de traza; abre una fila para ver sus detalles. Varias entradas con el mismo ID pueden corresponder a una misma operación, como laminar y enviar.

Si el panel indica que necesita iniciar sesión en **Cloudflare Access**, pulsa **Reload to sign in** y vuelve a entrar con tu cuenta autorizada. Un fallo de conexión o del túnel se indica por separado; en ese caso comprueba la conexión y pulsa **Refresh**.

## Desde la terminal

Con la impresora configurada, `.venv/bin/ffadv4manager wait --bed-below 40 --timeout 120`
espera, como máximo, dos minutos de consultas y pausas a que la cama reporte
menos de 40 °C. Termina con código `1` si no se cumple a tiempo. Si usas un
nombre de host y la resolución DNS tarda, usa la IP de la impresora.

`.venv/bin/ffadv4manager inspect pieza.gx` consulta el archivo local sin
conectarse a la impresora. Muestra el tamaño, el SHA-256 y los comentarios de
G-code que pueda reconocer en un GX válido. Para capturar JPEGs desde terminal,
usa `.venv/bin/ffadv4manager camera timelapse ./capturas --duration 60`: solo
guarda imágenes con la cama centrada (Y=0 ±1 mm antes y después de la captura).
Si no guarda ninguna imagen o falla la captura, termina con código `1`.

`upload` comprueba la estructura del GX antes de transferirlo, aunque indiques
un nombre distinto o uses `--no-convert`. La comprobación no valida que las
instrucciones de impresión sean seguras. Las alertas de terminal con `notify`
requieren una sesión de escritorio con `notify-send`.

## Dónde seguir

- [Instalar y arrancar en Linux](../README.md#instalación-en-linux)
- [Configurar acceso remoto protegido](DEPLOY_CLOUDFLARE.md)
- [Integración de impresora, validación y procedencia de archivos](PRINTER_INTEGRATION.md)
- [Referencia de terminal](CLI.md) y [API web](WEB_API.md)
