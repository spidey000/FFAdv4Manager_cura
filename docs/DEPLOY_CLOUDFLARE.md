# Acceso remoto seguro — Cloudflare Tunnel + Cloudflare Access

Esta guía complementa las [instrucciones de instalación de AD4 Studio](../AGENTS.md) y el [README](../README.md). Permite acceder desde Internet al **servidor Linux local** sin abrir los puertos de la impresora.

> **Importante:** Cloudflare Tunnel publica una dirección web; **Cloudflare Access controla quién puede entrar**. Configura y prueba Access antes de hacer pública la ruta. AD4 Studio realiza además su propia verificación del JWT de Access.

## Requisitos

- AD4 Studio instalado y funcionando en Linux: `http://127.0.0.1:8765/`.
- Impresora Adventurer 4 en la misma LAN del servidor, si quieres controlar hardware.
- Cuenta Cloudflare, dominio gestionado allí y Cloudflare Zero Trust.
- `cloudflared` instalado en el servidor desde las [instrucciones oficiales](https://developers.cloudflare.com/tunnel/downloads/). No dupliques un servicio existente.

## 1. Crear la protección de Cloudflare Access

1. En **Zero Trust → Access controls → Applications**, crea una aplicación **Self-hosted and private** y selecciona **Add public hostname**.
2. Protege el **hostname completo** que utilizarás, por ejemplo `impresora.example.com`, incluidas la web, cámara y rutas `/api/*`.
3. Configura una política **Allow** que incluya **solo** tu correo o usuarios autorizados; activa MFA cuando esté disponible. No crees una política Bypass ni excepciones públicas.
4. Guarda el **Application AUD tag** y tu dominio del equipo, por ejemplo `mi-equipo.cloudflareaccess.com`.

El backend de AD4 Studio está preparado para una dirección de correo autorizada concreta. Si quieres acceso para más usuarios será necesario adaptar previamente esa política interna: una política Allow amplia en Cloudflare no elimina el filtro de correo del servidor.

## 2. Crear el túnel y su ruta

1. En **Cloudflare → Networking → Tunnels** crea un túnel administrado desde el panel, o utiliza uno existente.
2. Sigue el procedimiento oficial para instalar `cloudflared` en Linux. Para un túnel nuevo puedes usar el comando que proporciona el panel, del tipo:

   ```bash
   sudo cloudflared service install TOKEN_DEL_TUNEL
   ```

   El token es secreto: no lo pegues en issues, chats públicos, logs, README ni archivos versionados. Si ya tienes un servicio `cloudflared` en el servidor, añade una ruta al túnel existente en vez de instalar un segundo servicio.

3. En **Routes → Add route → Published application**, configura el hostname `impresora.example.com` apuntando al servicio **`http://127.0.0.1:8765`**.
4. Mantén el `Host` original `impresora.example.com` (no lo sobrescribas con `localhost`). Revisa que no haya reglas de Access de exclusión para `/api/`.

No abras ni redirijas desde el router los puertos **8765**, **8899** ni **8080**. El origen local solo escucha en `127.0.0.1`.

## 3. Configurar la validación del servidor

El servidor exige estas **cuatro variables de entorno**. Sustituye sus valores por los propios; la URL debe ser HTTPS, sin ruta ni barra final:

```dotenv
CF_ACCESS_TEAM_DOMAIN=mi-equipo.cloudflareaccess.com
CF_ACCESS_AUD=AUD_DE_LA_APLICACION
CF_ACCESS_EMAIL=correo-autorizado@example.com
CF_ACCESS_PUBLIC_ORIGIN=https://impresora.example.com
```

Para una prueba manual, expórtalas en la misma shell y arranca:

```bash
.venv/bin/ffadv4manager-cura --require-access
```

Para mantener la aplicación ejecutándose después de cerrar la terminal, guarda los valores en un fichero privado, por ejemplo `/etc/ad4-studio/access.env`, **fuera del repositorio**, y configura systemd. Este ejemplo supone que la instalación está en `/opt/FFAdv4Manager_cura`, que ya existe un usuario Linux dedicado `ad4studio` y que ese usuario tiene acceso a los archivos y a la configuración de la impresora:

```ini
[Unit]
Description=AD4 Studio (protected by Cloudflare Access)
After=network-online.target
Wants=network-online.target

[Service]
User=ad4studio
WorkingDirectory=/opt/FFAdv4Manager_cura
EnvironmentFile=/etc/ad4-studio/access.env
ExecStart=/opt/FFAdv4Manager_cura/.venv/bin/ffadv4manager-cura --require-access
Restart=on-failure
NoNewPrivileges=true

[Install]
WantedBy=multi-user.target
```

Guarda el servicio como `/etc/systemd/system/ad4-studio.service`; protege el fichero de entorno (por ejemplo, propietario `root`, permisos `0600`) y activa el servicio:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now ad4-studio.service
sudo systemctl status ad4-studio.service
```

Si tu instalación y usuario tienen nombres diferentes, adapta **solo** esas rutas y el usuario. La configuración de `ffadv4manager` debe existir para el mismo usuario que ejecuta el servicio o proporcionarse mediante `FFADV4MANAGER_CONFIG`.

Con `--require-access`, el proceso **rechaza el arranque** si faltan las variables de Access. Una petición directa a `http://127.0.0.1:8765` no incluirá el JWT de Access y será rechazada: eso es normal en modo protegido.

### Programación por cron

El servidor ejecuta las impresiones programadas mientras está arrancado, pero
para que un trabajo se inicie aunque el servicio web esté caído o reiniciándose,
añade una entrada de cron con el mismo usuario, la misma configuración y el
mismo `AD4_DATA_DIR` que el servicio:

```text
* * * * * cd /opt/FFAdv4Manager_cura && AD4_DATA_DIR=/home/ad4studio/.local/share/ffadv4manager-cura /opt/FFAdv4Manager_cura/.venv/bin/ffadv4manager schedule run --json >> /home/ad4studio/.local/share/ffadv4manager-cura/scheduler-cron.log 2>&1
```

`schedule run` es idempotente: si no hay nada vencido termina con código `0`;
si la impresora no está READY/IDLE o el archivo desapareció, guarda el aviso en
**App → Notifications** y termina con código `1`. El servidor y cron comparten
el bloqueo de ejecución, por lo que no lanzan dos impresiones del mismo
trabajo. Instala la entrada con `crontab -e` como el usuario del servicio
(`ad4studio` en este ejemplo); no uses `root` si el servicio corre como
`ad4studio`.

## 4. Verificación sin imprimir

- Desde datos móviles o una red externa, abre `https://impresora.example.com`. Confirma que se exige iniciar sesión con Cloudflare Access.
- Con el correo autorizado, comprueba que cargan el editor, los ajustes y la información de estado. La esquina inferior derecha del visor muestra las versiones **UI** y **API** por separado.
- Prueba un usuario no autorizado o una sesión anónima: **no** debe entrar.
- Revisa que no hayas publicado excepciones para las rutas API, cámara o archivos.
- No subas archivos, no actives ventiladores ni inicies impresiones solo para probar el túnel.

## 5. Actualizar una instalación existente

Actualiza con la impresora, el laminador y la grabación inactivos. Usa el
directorio indicado por `systemctl show -p WorkingDirectory ad4-studio.service`
y la cuenta con permiso de escritura sobre esa instalación. Si hay cambios
locales, revísalos antes de actualizar la copia.

```bash
git pull --ff-only --recurse-submodules &&
  sudo systemctl stop ad4-studio.service &&
  bash scripts/install.sh &&
  sudo systemctl start ad4-studio.service &&
  systemctl is-active ad4-studio.service
```

Arranca el servicio solo si el instalador termina correctamente. No hace falta
recrear el túnel, reiniciar `cloudflared` ni cambiar las políticas de Access.
Recarga la web autenticada y comprueba las versiones y el estado. Si la IP de
la impresora cambió, **Printer → Discover** la busca desde el servidor Linux
y puede actualizar los valores predeterminados del usuario del servicio. No
subas archivos ni inicies impresiones para verificar el despliegue.

## Problemas habituales

- **Error 502 en Cloudflare:** asegúrate de que AD4 Studio esté arrancado y el destino del túnel sea `http://127.0.0.1:8765` en **el mismo servidor**.
- **401 después de iniciar sesión:** comprueba `CF_ACCESS_TEAM_DOMAIN`, `CF_ACCESS_AUD`, `CF_ACCESS_EMAIL`, `CF_ACCESS_PUBLIC_ORIGIN` y que no se esté modificando el encabezado `Host`.
- **Access pide login pero la UI no carga:** revisa si la política cubre el hostname completo y los recursos/API.
- **cloudflared service already installed:** usa el túnel existente; no reinstales ni elimines servicios compartidos.
- **La web carga pero no hay impresora:** abre [Printer → Discover](GUIA_DE_USO.md#1-encuentra-la-impresora-opcional-para-laminar). Comprueba que el servidor Linux puede alcanzar la impresora por la LAN, aunque se esté usando la web desde otra red. Si sigue sin aparecer, revisa `iproute2`, la IP y el aislamiento Wi‑Fi; ejecuta `.venv/bin/ffadv4manager doctor` como usuario del servicio, con la misma configuración de conexión.

Fuentes: [crear Cloudflare Tunnel](https://developers.cloudflare.com/tunnel/get-started/), [proteger con Access](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/self-hosted-public-app/) y [tokens del túnel](https://developers.cloudflare.com/tunnel/reference/tunnel-tokens/).
