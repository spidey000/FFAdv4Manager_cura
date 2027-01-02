<div align="center">

# 🖨️ AD4 Studio
### Un espacio de trabajo para tu FlashForge Adventurer 4

**Prepara modelos · Ajusta Cura · Lamina en Linux · Envía a la impresora · Supervisa la impresión**

[![CI](https://github.com/spidey000/FFAdv4Manager_cura/actions/workflows/ci.yml/badge.svg)](https://github.com/spidey000/FFAdv4Manager_cura/actions/workflows/ci.yml)
[![Native CuraEngine](https://github.com/spidey000/FFAdv4Manager_cura/actions/workflows/native-engine.yml/badge.svg)](https://github.com/spidey000/FFAdv4Manager_cura/actions/workflows/native-engine.yml)
[![GitHub Pages](https://github.com/spidey000/FFAdv4Manager_cura/actions/workflows/pages.yml/badge.svg)](https://spidey000.github.io/FFAdv4Manager_cura/)
[![License: GPLv3 / AGPLv3](https://img.shields.io/badge/license-GPLv3%20%2B%20AGPLv3-informational)](#licencias-y-créditos)

[**Probar la impresora simulada**](https://ad4-ui-demo-preview.vercel.app/) ·
[**Editor en GitHub Pages**](https://spidey000.github.io/FFAdv4Manager_cura/) ·
[**Guía de uso**](docs/GUIA_DE_USO.md) ·
[**Instalar**](#instalación-en-linux) ·
[**Documentación técnica**](#documentación-y-desarrollo)

</div>

## Qué es AD4 Studio

AD4 Studio es una aplicación web para preparar y supervisar impresiones con una **FlashForge Adventurer 4**. Su objetivo es reunir en una sola interfaz la edición del modelo, los ajustes de Cura, la revisión de las capas y el control de la impresora. Puedes usarla desde un ordenador o un móvil; el laminado y la comunicación con la impresora los hace un servidor Linux, no el navegador.

**¿Es tu primera vez?** En la [demo de Vercel](https://ad4-ui-demo-preview.vercel.app/), abre **Simulator → Printing** para ver cómo avanzan el porcentaje y los tiempos. Es la misma interfaz que se instala en Linux, con respuestas simuladas en la pestaña. **No hay servidor de AD4, laminado real ni conexión a una impresora.** [Cómo publicarla desde el mismo código](docs/DEPLOY_VERCEL.md).

La [demo de GitHub Pages](https://spidey000.github.io/FFAdv4Manager_cura/) permite explorar el editor con los controles de impresión desactivados. Si tienes una instalación Linux, sigue la [guía de uso](docs/GUIA_DE_USO.md): puedes laminar y exportar archivos aunque la impresora no esté conectada.

## Así se ve

[![AD4 Studio: visor 3D real en escritorio](https://spidey000.github.io/FFAdv4Manager_cura/screenshots/ad4-studio-desktop.png)](https://spidey000.github.io/FFAdv4Manager_cura/)

<div align="center">
  <img src="https://spidey000.github.io/FFAdv4Manager_cura/screenshots/ad4-studio-mobile.png" alt="AD4 Studio en móvil: visor 3D y herramientas" width="43%" />
  &nbsp;
  <img src="https://spidey000.github.io/FFAdv4Manager_cura/screenshots/ad4-studio-settings-mobile.png" alt="AD4 Studio en móvil: ajustes de impresión de Cura" width="43%" />
  <p><sub>Capturas auténticas generadas con Chromium durante la publicación de GitHub Pages: escritorio, visor móvil y ajustes móviles. Muestran la demo estática, sin hardware conectado.</sub></p>
</div>

El modelo de la demo es un [3DBenchy original](docs/DEMO_BENCHY.md). Su G-code de ejemplo muestra trayectorias reales, pero se generó fuera de AD4 Studio y **no es apto para imprimir** en la Adventurer 4.

## Qué puedes hacer

| Área | Funciones |
| --- | --- |
| **Editor 3D** | Importación STL/3MF, varios modelos, selección, ocultar/mostrar, mover y girar, ajustar X/Y/Z en milímetros con candados independientes y escalado proporcional de los ejes libres, controles táctiles y vistas de cámara. |
| **Ajustes de Cura** | Catálogo de parámetros de Mosaic/Cura, filtros All/Basic/Advanced/Expert, categorías Quality/Strength/Speed/Support/Material, búsqueda, presets locales y restauración de valores. Los perfiles de impresión usan **Infill Before Walls** desactivado por defecto: primero se imprimen las paredes. Ayuda contextual de [SettingsGuide](https://github.com/Ghostkeeper/SettingsGuide). |
| **Laminado y capas** | **Slice model** calcula las instrucciones de impresión con CuraEngine en Linux. Revisa las trayectorias por capas y las estimaciones de tiempo y filamento. **Print info** estima el coste de filamento y electricidad con las tarifas de **App → Print costs**. |
| **Trabajos guardados** | Recuperación opcional de un trabajo con modelo y biblioteca plegable en **App → Saved jobs** para buscar, restaurar, previsualizar o descargar. |
| **Archivos y envío** | Inspección de G-code/GX, conversión a GX con miniatura y metadatos, subida para guardar, imprimir tras confirmación o [programar el inicio](docs/GUIA_DE_USO.md#programar-una-impresión). |
| **Gestor de impresora** | Detección LAN, conexiones y perfiles, estado, temperaturas, apertura y borrado de archivos almacenados, miniaturas M662, diagnósticos, cámara MJPEG, ventiladores, luz del extrusor y controles de pausa/reanudación/cancelación. |
| **Timelapse** | Captura de la cámara por intervalo o por capa Z **estimada** cuando hay datos disponibles; inicio opcional asociado a una impresión, MP4 persistentes y galería para ver, descargar o borrar. |
| **Impresión actual** | Cámara y representación 3D lado a lado, posición M114 y capa estimada a partir de alturas de depósito de material. Diferenciación explícita de la procedencia del G-code. |

### Qué cambió y por qué

| Cambio | Qué consigues |
| --- | --- |
| **Slice model** sustituye a **Generate toolpath** | La acción es más clara: lamina el modelo sin enviarlo ni iniciar una impresión. |
| Recuperación opcional al abrir o recargar | **Accept** recupera el trabajo ofrecido. **Discard** o esperar 10 segundos deja el editor vacío sin borrar la copia, que se vuelve a ofrecer al recargar. |
| **App → Saved jobs** empieza plegado | La biblioteca deja espacio para los demás ajustes de App; el contador queda visible y conservas la búsqueda y las acciones al desplegarla. |
| **Printer → Discover** verifica la Adventurer 4 por TCP | Si el router cambia la IP, puedes volver a encontrar la impresora sin escribir la dirección. Si solo se detecta una Adventurer 4, se guarda como predeterminada; si hay varias, eliges cuál usar. El nombre o el puerto abierto por sí solos no identifican el modelo. |
| Arranque sin pantalla completa | El aviso de carga queda en el visor; **App** y **Printer** siguen accesibles mientras se prepara el editor. |

## Instalación en Linux

Pensado principalmente para **Ubuntu 24.04** u otra distribución Linux reciente. La máquina Linux debe poder alcanzar la impresora en la **misma red local**.

**Requisitos:** Python 3.10 o superior (incluido <code>venv</code>), Git, Node.js **20+**, npm, CMake **3.20+**, Ninja y compilador **C++20** (por ejemplo GCC 12+). La compilación inicial del motor requiere Internet para obtener dependencias de GitHub, Conan Center y SourceForge.

### 1. Prepara el sistema

En Ubuntu instala las dependencias de compilación. Comprueba también que tu Node.js sea 20 o superior:

~~~bash
sudo apt update
sudo apt install -y git python3 python3-venv python3-pip build-essential cmake ninja-build iproute2
node --version
npm --version
~~~

Si Node.js es antiguo, instala una versión LTS 20+ antes de continuar.

### 2. Descarga e instala

~~~bash
git clone --recurse-submodules https://github.com/spidey000/FFAdv4Manager_cura.git
cd FFAdv4Manager_cura
bash scripts/install.sh
~~~

El instalador prepara **<code>.venv/</code>** para Python, construye **<code>frontend/</code>** a partir del submódulo fijado de MosaicSlicer y, salvo configuración contraria, compila un CuraEngine compatible en **<code>.local/curaengine/</code>**. No instala paquetes Python globalmente. La primera compilación del motor puede ser considerable.

### 3. Arranca AD4 Studio

~~~bash
.venv/bin/ffadv4manager-cura
~~~

Abre **http://127.0.0.1:8765/** en el navegador del propio servidor. Por defecto el servicio escucha solo en loopback: no expongas el puerto directamente a Internet. Comprueba la disponibilidad del motor en **http://127.0.0.1:8765/api/slice/engine**.

### 4. Conecta tu Adventurer 4 (opcional)

Con la impresora encendida y al alcance del servidor por la red local, abre **Printer**, despliega la cabecera de estado y pulsa **Discover**. Puedes usar Wi‑Fi; lo importante es que la red permita la comunicación con el servidor. Si ya conoces la IP, también puedes configurar un perfil en **Printer → Diagnostics**. Para recuperar una IP que cambió y resolver problemas de detección, consulta la [guía de conexión](docs/GUIA_DE_USO.md#1-encuentra-la-impresora-opcional-para-laminar). No hace falta enviar un archivo ni iniciar una impresión para comprobar la conexión.

<details>
<summary><strong>Opciones de instalación y resolución de problemas</strong></summary>

- Si necesitas repetir solo la compilación nativa: <code>bash scripts/build_engine.sh</code>.
- Para usar un ejecutable ya verificado con soporte de ajustes resueltos <code>-r</code>: <code>export AD4_CURAENGINE_BIN=/ruta/absoluta/CuraEngine</code> antes de arrancar el servidor.
- Para preparar solo la UI sin compilar el motor (pruebas o demo): <code>AD4_SKIP_ENGINE_BUILD=1 bash scripts/install.sh</code>. Sin un motor compatible instalado, **Slice model** no puede laminar.
- Para limitar trabajos simultáneos durante la compilación: <code>AD4_BUILD_JOBS=2 bash scripts/build_engine.sh</code>.
- Si el aviso **Preparing the model editor…** no desaparece o aparece un error de arranque, comprueba que se hayan inicializado los submódulos y que <code>scripts/install.sh</code> haya terminado, incluida la compilación del frontend.
- Si el motor devuelve HTTP 503 en <code>/api/slice/engine</code>, revisa la compilación y la variable <code>AD4_CURAENGINE_BIN</code>; instalar un CuraEngine convencional no garantiza compatibilidad.
- Si no hay comunicación con la impresora, ejecuta <code>.venv/bin/ffadv4manager doctor</code> y revisa host, red y puertos. El visor y los ajustes pueden seguir funcionando sin impresora.

</details>

## De STL a una impresión

1. **Preview → Open model:** importa un STL/3MF y ajusta su posición, orientación y tamaño en la plataforma virtual.
2. **Print y Filament:** elige cómo se imprime la pieza. Revisa material, temperatura, altura de capa, relleno y soportes.
3. **Slice model → Layers:** convierte el modelo en instrucciones G-code y revisa las trayectorias. **Print info** estima tiempo, filamento y costes si configuras tus precios en **App → Print costs**. Todavía no se envía nada.
4. **Download GX** para USB o **Download G-code** desde la flecha. **Send only** guarda el GX en la impresora; su flecha abre **Send and schedule** para subirlo ahora y programar el inicio. **Send + print** solicita imprimir tras confirmar. En **App → GX job files** puedes ordenar etiquetas del nombre y previsualizar el resultado.
5. **Printer:** comprueba el progreso y las temperaturas, consulta la cámara y, si hay una fuente G-code disponible, revisa la capa estimada. También puedes grabar un timelapse.

### Qué sucede por dentro

```mermaid
flowchart LR
    Browser["Navegador: editor de modelos y visor de capas"] -->|Modelo y ajustes| Server["Servidor Linux: AD4 Studio"]
    Server --> Engine["CuraEngine: genera G-code y estimaciones"]
    Engine --> Server
    Server -->|G-code para revisar o exportar| Browser
    Server <-->|Envío GX y consultas por red local| Printer["FlashForge Adventurer 4"]
```

El servidor usa **FFAdv4Manager** para conectar con la impresora. Las copias de **Saved jobs** se guardan en el navegador, no en la impresora ni en una cuenta.

## Estado y límites importantes

Este proyecto está en **desarrollo activo (alpha)** y está diseñado para la Adventurer 4. Las estimaciones y las pruebas automáticas no sustituyen la comprobación en tu impresora.

- **Verificado en CI:** carga de STL real en Chromium, interfaz móvil y de escritorio, generación de G-code con CuraEngine compilado en Ubuntu 24.04, conversión a GX, metadatos térmicos, análisis de capas y pruebas de API/CLI con impresora simulada. [Ver workflows](https://github.com/spidey000/FFAdv4Manager_cura/actions).
- **Validación física limitada:** se ha comprobado la identificación por TCP en una Adventurer 4 por Wi‑Fi. Eso no valida cada firmware, las impresiones reales, la cámara ni el resultado de otros comandos. Un test con impresora simulada **no acredita** un resultado físico.
- **Capa estimada, no telemetría exacta:** Adventurer 4 devuelve posición Z mediante M114 y porcentaje mediante M27; la capa se infiere de alturas depositadas en el archivo. Los Z-hop no crean una capa nueva, pero no se conoce la línea exacta ejecutada ni hay sincronización de fotogramas con la cámara.
- **Archivos en la impresora:** M661 lista archivos y M662 recupera miniaturas, no G-code. **View** y **Toolpath** pueden descargar el GX/G-code mediante el mecanismo descrito en la [integración de impresora](docs/PRINTER_INTEGRATION.md); su compatibilidad depende del firmware y del acceso de la impresora al receptor del servidor por LAN. El visor del trabajo activo también admite copias retenidas y archivos asociados por el usuario.
- **Seguridad:** se aplican comprobaciones térmicas y de archivos, pero el operador debe revisar temperaturas, homing, geometría, superficie y máquina antes de iniciar cualquier impresión. Los límites para el perfil PLA integrado son 220 °C para boquilla y 65 °C para cama.

Para acceso remoto o para actualizar un servicio ya instalado, consulta la [guía de despliegue protegido](docs/DEPLOY_CLOUDFLARE.md). No publiques los puertos **8899/8080** de la impresora ni el servidor local sin la protección prevista.

## Documentación y desarrollo

| Documento | Para qué sirve |
| --- | --- |
| [Guía de uso](docs/GUIA_DE_USO.md) | De la primera visita a la revisión, el envío y el seguimiento de una impresión |
| [Gestor y visor de impresión actual](docs/PRINTER_INTEGRATION.md) | Conexiones, diagnósticos, origen del archivo, cámara y limitaciones |
| [3DBenchy demo](docs/DEMO_BENCHY.md) | Procedencia del STL original y G-code visual, validación de activos y limitaciones |
| [Referencia CLI](docs/CLI.md) | Comandos y opciones de <code>ffadv4manager</code> |
| [API web](docs/WEB_API.md) | Endpoints locales y requisitos de autorización |
| [Acceso a `/data` y descarga remota](docs/descubrimientos/AD4_ACCESO_DATA_Y_DESCARGA_REMOTA.md) | Investigación de seguridad y PoC de descarga de archivos de la Adventurer 4 v2.2.4 |
| [Formato GX](docs/AD4_GX_METADATA.md) | Metadatos, miniaturas y validación |
| [Demo pública en Vercel](docs/DEPLOY_VERCEL.md) | Publicar la UI local sin backend y probar cambios en Preview |
| [Despliegue protegido](docs/DEPLOY_CLOUDFLARE.md) | Acceso remoto y seguridad |
| [Auditoría de UI](docs/AD4_UI_REGRESSION_TESTS.md) y [avisos del visor](docs/VIEWER_ERROR_CODES.md) | Pruebas y diagnóstico de problemas de importación, laminado y previsualización |
| [Backlog de interfaz](docs/AD4_STUDIO_UI_BACKLOG.md) | Referencia histórica de diseño; no describe qué está disponible hoy |
| [Instalación para agentes](AGENTS.md) | Guía breve para instalar, conectar la impresora y arrancar AD4 Studio |

El código de la UI propia está en **<code>overlays/mosaic/</code>**. El directorio **<code>frontend/</code>** se genera con <code>scripts/prepare_mosaic.py</code> a partir del submódulo; **no debe modificarse como código fuente**. La API y CuraEngine están en <code>server/</code>, la lógica de impresora en <code>ffadv4manager/</code>, y los tests en <code>tests/</code>.

Para una comprobación local rápida tras instalar:

~~~bash
.venv/bin/python -m pip install pytest
.venv/bin/python -m pytest -q tests/cli tests/server tests/integration tests/cura tests/ui
~~~

Para verificar la cadena con motor real (requiere CuraEngine nativo y Chromium/Playwright):

~~~bash
.venv/bin/python scripts/verify_native_slicing.py --output-dir /tmp/ad4-native-validation
~~~

La verificación usa un servidor local temporal sin impresora. Comprueba los
perfiles integrados, guardados e importados, las ediciones manuales y la
separación real entre trayectorias de soporte y de relleno en el G-code.
Guarda las mediciones en `dependencies.json`.

Para recorrer también todo el catálogo, añade `--all-settings`. Esta prueba
tarda varios minutos. Modifica un ajuste cada vez en Chromium, comprueba los
valores y condiciones de cada campo, restablece el ajuste y ejecuta el motor
nativo con la configuración capturada. `catalog.json` distingue valores
fijos, cambios calculados y cambios de disponibilidad. Incluye ajustes
ocultos y casos de malla modificadora sin pieza imprimible. Los valores de
prueba son sintéticos y deben mantenerse fuera de los perfiles de impresión.

~~~bash
.venv/bin/python scripts/verify_native_slicing.py --all-settings --output-dir /tmp/ad4-catalog
~~~

## Licencias y créditos

AD4 Studio integra componentes con **licencias distintas**. El CLI importado mantiene **GPL-3.0-or-later**; [MosaicSlicer](https://github.com/ading2210/MosaicSlicer), CuraEngine y [SettingsGuide](https://github.com/Ghostkeeper/SettingsGuide) mantienen sus respectivas obligaciones **AGPL-3.0**. Conserva avisos de copyright, atribuciones y las obligaciones de disponibilidad del código fuente (incluida la prestación por red cuando aplique). Consulta [LICENSE](LICENSE), [LICENSES](LICENSES) y [third_party_licenses](third_party_licenses).

---

<div align="center"><sub>Proyecto comunitario no afiliado a FlashForge ni a UltiMaker. Operar una impresora 3D exige supervisión y validación en el equipo físico.</sub></div>
