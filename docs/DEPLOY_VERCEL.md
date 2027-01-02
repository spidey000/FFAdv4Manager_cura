# Publicar la UI de main en Vercel sin backend

La [demo pública](https://ad4-ui-demo-preview.vercel.app/) usa el entorno **Production del proyecto de prueba `ad4-ui-demo-preview`**, no el de la impresora. Se puede visitar sin cuenta de Vercel. Las URL de Preview y de despliegues individuales pueden requerir autenticación. No desactives la protección de otros proyectos.

## Una única UI

Mantén el código de la aplicación en [main](https://github.com/spidey000/FFAdv4Manager_cura/tree/main). Usa **otro directorio** para esta rama: no cambies la rama de tu instalación local. No copies `frontend/`, no mezcles `main` en `ui-demo-mock` y no subas `dist/` ni `.vercel/`.

Cada compilación ejecuta `publish/build.sh`: descarga el último `main` remoto en un directorio temporal, inicializa sus dependencias en las revisiones fijadas por esa rama y ejecuta su `scripts/prepare_mosaic.py` y el build de producción de la UI. `publish/simulator.py` conecta la simulación solo en el frontend generado: carga las respuestas locales antes del cliente HTTP, habilita el ejemplo 3DBenchy y usa imágenes simuladas. Si cambia un punto de integración, el proceso falla en vez de publicar una UI sin aislar. El directorio temporal se borra al salir.

## Publicación automática

Cada `push` a `main`, incluidas las fusiones, activa [Publish AD4 Studio demo to Vercel](https://github.com/spidey000/FFAdv4Manager_cura/actions/workflows/vercel.yml). El [workflow de main](https://github.com/spidey000/FFAdv4Manager_cura/blob/main/.github/workflows/vercel.yml) descarga `ui-demo-mock`, ejecuta `bash publish/prepare.sh production` y despliega únicamente los archivos estáticos ya verificados. Los cambios en otras ramas y los pull requests no publican en Vercel.

Si llegan varios `push` seguidos, el más reciente cancela la ejecución anterior. Antes de publicar, la revisión compilada debe coincidir tanto con el SHA del evento como con el último `main` remoto. Si fallan las comprobaciones, se conserva la publicación anterior. El SHA completo aparece en Actions, en `.main-revision` y en los metadatos `mainSha` del despliegue. La UI muestra su identificador corto.

### Acceso de GitHub Actions

El repositorio usa las variables de Actions `VERCEL_ORG_ID` y `VERCEL_PROJECT_ID`, tomadas del proyecto `ad4-ui-demo-preview`. No guardes un token permanente. La [política OIDC de Vercel](https://vercel.com/docs/cli/oidc) `ad4-ui-demo-main` emite una credencial temporal para ese proyecto y solo acepta eventos `push` de este repositorio en `refs/heads/main` con el workflow `.github/workflows/vercel.yml`. Autoriza los comandos `deploy` y `env pull (production)`. Si renombras el repositorio o el workflow, actualiza primero la política. No actives también la integración Git de Vercel: duplicaría los despliegues.

## Preparación manual opcional

Necesitas Git, Bash, Node.js con npm, Python 3 con `venv`, `jq`, `diff`, la CLI `vercel` y acceso a Internet. Para desplegar necesitas permiso en el proyecto de prueba. No necesitas una impresora, CuraEngine, credenciales de impresora ni el servidor de AD4.

```bash
git clone --single-branch --branch ui-demo-mock https://github.com/spidey000/FFAdv4Manager_cura.git ad4-publicacion
cd ad4-publicacion
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install pytest playwright
python3 -m playwright install chromium
vercel login
vercel link --project ad4-ui-demo-preview --scope jodin0099s-projects
```

Enlaza únicamente el directorio de publicación al proyecto existente. No hace falta conectar el repositorio a la integración Git de Vercel. En sesiones posteriores, entra en `ad4-publicacion`, ejecuta `git pull --ff-only` para actualizar el proceso de publicación y activa `.venv`.

## Publicación manual

Para **Production de la demo**, con la URL pública estable:

```bash
bash publish/prepare.sh production && \
  vercel deploy --prebuilt --prod --archive=tgz --yes --meta "mainSha=$(cat .main-revision)"
```

Para una **Preview** sin cambiar la URL pública, cuando el proyecto ya tiene un despliegue de producción:

```bash
bash publish/prepare.sh preview && \
  vercel deploy --prebuilt --environment preview --archive=tgz --yes --meta "mainSha=$(cat .main-revision)"
```

`prepare.sh` verifica la rama y el proyecto, compila con Vercel, comprueba que la salida es solo estática y ejecuta las pruebas en Chromium. También rechaza la compilación si `main` ha avanzado mientras preparaba la publicación. Si falla, **no ejecutes el comando de despliegue por separado**. Para comprobar solo la UI en local, sin credenciales de Vercel, ejecuta `bash publish/build.sh && python3 -m pytest -q publish/test_ui_demo.py`.

## Comprobación en el navegador

1. Comprueba con `vercel inspect URL_DEL_DESPLIEGUE` que el proyecto y el entorno son los previstos y que el estado es `Ready`. Para Production abre la [URL pública](https://ad4-ui-demo-preview.vercel.app/) en una ventana privada.
2. Comprueba que se puede navegar inmediatamente, que el aviso desaparece a los 10 segundos y que **Simulator** queda centrado en el borde derecho. Ciérralo pulsando fuera o con Escape.
3. Prueba **File → 3DBenchy** y el laminado. En **Simulator → Printing** deben avanzar el porcentaje y el tiempo a 60×. Las acciones se simulan en la pestaña; recargar reinicia el estado de la impresora. No deben salir solicitudes de red a `/api/`.
