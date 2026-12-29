| **Printer → Files** | Lista archivos de la impresora. En la sección de carga puedes inspeccionar un GX/G-code propio o convertir G-code a GX. **View** descarga el GX de la impresora y abre la pantalla de capas para revisar el laminado; la copia descargada queda disponible para el visor. La **X roja** de cada fila borra ese archivo de la memoria de la impresora tras confirmarlo; la impresora debe estar READY o IDLE. **Print stored file** es una acción separada. |
- **Printer → Overview** muestra el trabajo actual, el progreso, la temperatura y, si está disponible, la cámara. Puedes pausar, reanudar, cancelar y controlar en la misma fila el ventilador de capa y el ventilador de caja, con **On/Off** para cada uno; son acciones sobre la máquina real.
- **Camera** y **Toolpath** en la vista actual tienen interruptores independientes. **Take snapshot** muestra una foto fija y deja **Camera** encendido mientras la foto está visible. Apágalo para ocultar la foto y vuelve a encenderlo para regresar al vídeo. Si el trabajo activo no tiene un G-code retenido, **Toolpath** descarga automáticamente el GX/G-code de la impresora y representa la trayectoria; si la descarga falla, el motivo aparece en esa misma vista. La capa se estima a partir de la altura de la boquilla, no de la instrucción exacta que está ejecutando la impresora.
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
