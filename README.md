# AD4 Studio · publicación de la demo

[Abrir la demo pública](https://ad4-ui-demo-preview.vercel.app/) · [Instrucciones de despliegue](docs/DEPLOY_VERCEL.md) · [Código de la aplicación en main](https://github.com/spidey000/FFAdv4Manager_cura/tree/main)

Cada `push` a `main` inicia la [publicación automática en Vercel](https://github.com/spidey000/FFAdv4Manager_cura/actions/workflows/vercel.yml). La demo pública se actualiza cuando pasan las pruebas del navegador y la revisión compilada sigue siendo la última de `main`.

`ui-demo-mock` solo contiene el proceso de publicación, el simulador de navegador y sus comprobaciones. Los cambios de la interfaz se hacen una sola vez, en `main`. El flujo prepara la misma UI que en local y añade la simulación sobre una copia temporal. No hay que fusionar ramas ni copiar la aplicación aquí.

La demo no tiene servidor de AD4 ni conexión a una impresora. Abre **Simulator** a media altura en el borde derecho y elige **Printing** para ver el progreso. El aviso inicial no captura los clics y desaparece a los 10 segundos.
