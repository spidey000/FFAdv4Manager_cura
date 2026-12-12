# Adventurer 4: disparadores desde SD y coordenadas observadas

Fecha: 2026-12-10. Equipo: FlashForge Adventurer 4 original, firmware reportado por `M115`: **v2.2.4**. Se hicieron pruebas en LAN con la cama vacía y fría. Las coordenadas de `M114` son las que reporta el firmware: no son mediciones independientes de la posición física.

## ¿Puede un G-code en SD avisar al servidor?

Se creó un archivo de diagnóstico a partir del siguiente G-code y se empaquetó como `AD4_TL_NET_PROBE_01.gx` con el conversor del repositorio. **No se recomienda volver a ejecutarlo**: no contiene órdenes de movimiento ni temperaturas positivas, pero la impresora hizo movimientos de su rutina automática y no salió del estado de impresión durante la observación.

```gcode
;TIME:9
;LAYER_COUNT:1
M104 S0 T0
M140 S0
;LAYER:0
G4 P3000
M117 AD4_TL_NET_PROBE_01
M114
G4 P3000
M105
G4 P3000
;End Gcode
```

- La carga fue aceptada (`M28`/`M29`), el archivo apareció en el listado y el equipo devolvió `ok` a `M23`/`M24`. `M119` observó `BUILDING_FROM_SD` con el archivo correcto. **Eso no demuestra que llegara a ejecutar la línea `M117` ni las esperas.**
- Se abrieron conexiones TCP pasivas al puerto de control `8899` y se observó el tráfico TCP/UDP entre la impresora y el servidor en dos ventanas, una durante el inicio y otra posterior. En el primer tramo posterior a `M24` hubo siete paquetes de datos de la impresora al servidor, todos respuestas a `M119`; en la ventana posterior hubo ocho, también respuestas a `M119`. No se vio ningún mensaje espontáneo con el marcador (su aparición como nombre de archivo no cuenta), respuesta de posición/temperatura emitida por el G-code, UDP ni un intento de apertura de conexión TCP desde la impresora hacia el servidor. Las conexiones pasivas no recibieron datos; la segunda fue cerrada por la impresora.
- Con las temperaturas objetivo en cero, el equipo seguía marcando el trabajo al 100 % y `BUILDING_FROM_SD`. Se envió **una sola cancelación `M26`**, limitada al archivo de diagnóstico. El firmware confirmó recepción (`ok`), pero al terminar las comprobaciones seguía reportando ese trabajo activo. No se enviaron después órdenes de movimiento ni homing. Un `ok` no prueba que la cancelación se haya aplicado; comprobar en el panel antes de continuar.

**Conclusión:** no se observó un disparador LAN en esta prueba. No prueba que el firmware carezca de cualquier mecanismo ni que el comando se ejecutara. No se probó `M240`. La evidencia estática de la familia 2.2.4 sitúa `M118` junto al manejo de los límites del modelo; no tratarlo como un comando de texto hacia el host. La ayuda del firmware anuncia un timelapse nativo por pasos de progreso del 1 %, distinto de un disparo LAN por coordenada. Fuentes: [paquete de firmware de FlashForge](https://en.fss.flashforge.com/10000/software/184b554c571856583606d370bc63edf0.zip) y [control de contención y sondeo del proyecto](https://github.com/spidey000/FFAdv4Manager_cura/pull/52).

## Home, aparcamiento y límites: no son equivalentes

| Medida | X (mm) | Y (mm) | Z (mm) | Qué demuestra |
| --- | ---: | ---: | ---: | --- |
| En frío y `READY`, antes del ensayo | 0 | 0 | 0 | Posición lógica inicial; no se ordenó ni se observó un home inmediatamente anterior. |
| Rutina automática del trabajo de diagnóstico | −100 | +90 | 252,3 | Una muestra de `M114` tomada durante la rutina del firmware. No es una medición de finales de carrera. |
| Posición repetida durante el trabajo y después del `ok` de cancelación | −100 | +90 | 20 | La posición reportada se mantuvo mientras `M119` seguía indicando el trabajo activo. `Endstop` reportó `X-max:0 Y-max:0 Z-max:1`; el valor no basta para deducir dónde está cada interruptor. |
| Envolvente nominal del perfil Cura de 220 × 200 × 250 mm, XY centrado | −110 a +110 | −100 a +100 | 0 a 250 | Límites de impresión del perfil, **no** extremos mecánicos verificados. El Z de 252,3 observado durante la rutina no amplía el volumen imprimible. |

Los logs de una impresión anterior incluyen Y entre −93,000 y +92,999 mm. Junto al perfil centrado, son evidencia a favor de *Y lógico = 0 en el centro*, pero no sustituyen una calibración física ni confirman la coordenada del home. El `+90` observado no confirma ni descarta que un final de carrera esté en el lado de `−100`.

## Próxima verificación

1. Recuperar `READY` desde el panel, con objetivos de calentamiento en cero. Ejecutar el **Home nativo desde el panel** con la máquina supervisada y registrar `M114` y `M119` después de que se detenga. Marcar el centro físico usando la cámara. No buscar los topes con jogs a ciegas; documentar por separado recorrido declarado, rango comprobado y lectura en home.
2. Si se repite el ensayo de red, usar un trabajo corto y conocido que complete su ejecución, comprobar por separado que realmente alcanzó el marcador y observar el puerto antes y después. No asumir que una aceptación TCP al enviar un comando manual equivale a una notificación mientras se imprime desde la SD.
3. Probar un canal óptico: en los recursos de la pantalla del firmware, `M144` aparece junto al botón de apagar la luz (`morelightoff`), y `M145` junto al de encenderla (`morelighton`). Esto no prueba que funcionen desde SD. Se prepararon GX con inicio y fin del perfil Cura, un control en frío sin extrusión y variantes para luz (`M144/M145`), texto (`M117`) y respuestas (`M114/M105`). El control en frío no terminó (véase abajo); no se ejecutaron los candidatos. Comparar vídeo y tráfico con un control que complete. Si la luz responde, tratar el pulso como aviso, no como prueba de centrado.
4. Mientras no haya un evento LAN demostrado, usar el propio fotograma como confirmación visual de Y y el G-code solo para elegir cruces. La cámara integrada midió aproximadamente **5 FPS a 640 × 480** en reposo; el paso rápido por una ventana estrecha puede quedar entre dos fotogramas. No añadir consultas M114 para intentar compensarlo.

## Segundo ensayo: el GX de control en frío tampoco completó

Con la máquina en `READY` y objetivos de temperatura a cero, se cargó `AD4_00_CONTROL.gx`. No contiene `G4`, marcadores ni extrusión; incluye las rutinas de inicio y fin del perfil Cura y cuatro recorridos X lentos. Respondió a `M23/M24` y entró en `BUILDING_FROM_SD`. Durante el homing se vieron lecturas temporales como `Z=1000` o `X=1000`; **no son posiciones físicas ni topes utilizables**. Tras aproximadamente 58 s, `M114` pasó a `X=-15, Y=0, Z=120` y repitió esa lectura hasta el límite de 100 s. El bloque pedía `Z50`; la lectura divergente no demuestra por qué no avanzó.

En la ventana observada se recibieron 532 fotogramas y 66 paquetes TCP de aplicación de la impresora, todos asociados a consultas `M119`/`M114` o al `M26` de cancelación; no hubo UDP observado. Se envió una sola cancelación al trabajo de control. Devolvió `ok`, pero la última lectura indicaba `BUILDING_FROM_SD`, 100 % y consignas en cero. **No se enviaron `M144`, `M145`, `M117` ni las consultas incrustadas**. El resultado no indica si los candidatos funcionan; antes de probarlos hace falta recuperar `READY` y verificar una impresión corta conocida que complete.
