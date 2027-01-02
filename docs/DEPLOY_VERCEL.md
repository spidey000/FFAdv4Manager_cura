# Publicar la UI de AD4 Studio en Vercel sin backend

[Abre la demo pública](https://ad4-ui-demo-preview.vercel.app/) y pulsa **Simulator → Printing**. El reloj inicial es 60×: una impresión ficticia de 45 minutos tarda unos 45 segundos. Puedes pausar, reanudar y cancelar sin conectar una impresora. Las temperaturas, la cámara, los archivos y el laminado son simulados. **No uses el G-code de la demo para imprimir.**

## Una interfaz, dos modos

Edita la UI una sola vez en [overlays/mosaic/](../overlays/mosaic/). Para comparar Linux con Vercel usa **el mismo commit**, no solo el mismo número de versión. Ambos modos usan el mismo MosaicSlicer fijado por Git, [scripts/prepare_mosaic.py](../scripts/prepare_mosaic.py) y `npm run build:prod`. El directorio `frontend/` se genera de nuevo en cada compilación: no lo edites ni lo subas a Git.

- **Instalación local:** [scripts/install.sh](../scripts/install.sh) sin `AD4_UI_DEMO` prepara la UI para el servidor real. Sigue la [instalación en Linux](../README.md#instalación-en-linux).
- **Vercel:** [vercel.json](../vercel.json) ejecuta [scripts/build-vercel-ui-demo.sh](../scripts/build-vercel-ui-demo.sh) con `AD4_UI_DEMO=1` durante la preparación. Se añaden el aviso, el panel y el [simulador del navegador](../overlays/mosaic/public/ad4-ui-demo.js) antes de las peticiones de la UI. Solo se publica la salida estática de `frontend/dist/`. No instales el servidor, CuraEngine, funciones, proxies ni credenciales de impresora en Vercel.

## Preparar una copia de trabajo

Usa un directorio distinto del que sirve la instalación real: **compilar la demo reemplaza `frontend/`**. Necesitas Git, Bash, Python 3.10+ con `venv`, Node.js 20+, npm, `jq`, [Vercel CLI](https://vercel.com/docs/cli) y acceso al proyecto de la demo. Para probarla como visitante no necesitas cuenta.

```bash
git clone --branch ui-demo-mock https://github.com/spidey000/FFAdv4Manager_cura.git ad4-vercel
cd ad4-vercel
python3 -m venv .venv
.venv/bin/python -m pip install pytest playwright
.venv/bin/python -m playwright install chromium
vercel login
vercel link --project ad4-ui-demo-preview
```

Si la copia ya está vinculada, omite `vercel link`. Comprueba en `vercel project inspect ad4-ui-demo-preview` el equipo y el proyecto. No conectes el repositorio a despliegues automáticos. `.vercel/` contiene ajustes y puede contener secretos: déjala fuera de Git.

## Elegir el destino

- **`preview`** para probar cambios sin cambiar la URL estable. Es la opción habitual después del primer despliegue.
- **`production`** para publicar o actualizar la demo pública en `ad4-ui-demo-preview.vercel.app`. Es Production **del proyecto de demostración**, no del servicio Linux. Vercel exige que el [primer despliegue de un proyecto](https://vercel.com/docs/deployments/environments#first-deployment) sea de producción. Si aparece `first_deployment_production` y solo quieres una Preview, detente.

Desde la raíz, ejecuta el bloque en Bash. Cambia la primera línea a `destino=production` solo para actualizar la demo pública. Si cambias de destino, vuelve a compilar; no reutilices un paquete del otro entorno.

```bash
destino=preview
(
  set -euo pipefail
  case "$destino" in
    preview) opciones=(--environment preview) ;;
    production) opciones=(--prod) ;;
    *) exit 2 ;;
  esac
  test "$(git branch --show-current)" = ui-demo-mock
  test -z "$(git status --porcelain)"
  test "$(jq -r .projectName .vercel/project.json)" = ad4-ui-demo-preview
  revision=$(git rev-parse HEAD)
  echo "UI: $revision · Vercel: $destino"
  vercel pull --yes --environment "$destino"
  vercel build --yes "${opciones[@]}"

  out=.vercel/output
  jq -e --arg target "$destino" '.target == $target and (.builds | length == 1) and .builds[0].use == "@vercel/static-build"' "$out/builds.json"
  jq -e '(.daemons | length == 0) and (.crons | length == 0) and all(.routes[]; .dest == null or .dest == "/404.html")' "$out/config.json"
  test ! -e "$out/functions"
  test ! -e "$out/services"
  test ! -e "$out/static/api"
  test ! -e frontend/dist/api
  grep -Fq "ad4-ui-demo.js?rev=${revision:0:8}" "$out/static/index.html"
  for f in index.html ad4-ui-demo.js ad4-ui-demo.css js/app.mjs; do
    test -s "$out/static/$f"
    cmp "frontend/dist/$f" "$out/static/$f"
  done
  .venv/bin/python -m pytest -q tests/ui/test_ui_demo.py
  vercel deploy --prebuilt --archive=tgz "${opciones[@]}" --yes
)
```

El bloque se detiene si falla algún control. La prueba usa solo archivos estáticos locales y bloquea los intentos de red a `/api/`. Para probar sin publicar, omite la línea `vercel deploy`. Para repetir el proceso con cambios nuevos, confirma los cambios en Git y vuelve a ejecutar el bloque con la revisión que quieres probar.

## Verificar y compartir

1. Ejecuta `vercel inspect` seguido de la URL que devolvió `vercel deploy`. Comprueba **ad4-ui-demo-preview**, **Ready** y el destino elegido. La URL de inspección del panel no es la de la aplicación.
2. Para Production, abre [el dominio estable](https://ad4-ui-demo-preview.vercel.app/) en una ventana privada sin iniciar sesión. La URL única del despliegue puede exigir autenticación aunque el dominio estable sea público. Para una Preview protegida, usa [Share → Anyone with the link](https://vercel.com/docs/deployment-protection/methods-to-bypass-deployment-protection/sharable-links) en ese despliegue, sin quitar la protección del proyecto.
3. Comprueba **UI DEMO · SIMULATED AD4**, **API · simulated** y que la revisión de la UI coincida con los primeros ocho caracteres del commit. En **Simulator → Printing** debe subir el porcentaje y bajar el tiempo restante. En **Red** del navegador no debe aparecer tráfico a `/api/` al cargar, laminar, pausar, reanudar o cancelar. Si falta el aviso o hay tráfico real, no compartas el enlace.
