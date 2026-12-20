# WhatsApp Send

Interfaz web local para enviar mensajes personalizados por WhatsApp Web a partir de una base de contactos en Excel o CSV.

## ¿Qué incluye?

- **Contactos**: carga `whatsapp/Data/principal.xlsx` por defecto (si no existe, usa `whatsapp/Data/ejemplo.xlsx`), permite subir `.xlsx`, `.xlsm` o `.csv` (o arrastrarlos), elegir qué columna corresponde a nombres y cuál a teléfono, buscar y seleccionar destinatarios.
  - Los teléfonos se **validan y normalizan** con `phonenumbers` a formato internacional (Colombia como país por defecto; acepta números nacionales o con `+`/código de país).
  - Los **duplicados** se marcan para revisión y no se seleccionan automáticamente.
  - Límites de importación: **5000 filas** y **10 MB** por archivo.
  - **Bajas (opt-out)**: cada fila tiene un botón «Baja»/«Reactivar». Los números en baja se guardan en `whatsapp/Data/bajas.json`, se excluyen de los envíos y se muestran como «En baja».
- **Mensaje**: editor con variables `{nombre}`, `{primer_nombre}` y `{telefono}`, contador de caracteres, vista previa estilo WhatsApp y mensaje original restaurable. Se guarda tu borrador en el navegador.
- **Envío**: modo **simulación** (no abre nada, ideal para probar) o **envío real** con Playwright: abre una ventana de Chromium con un perfil dedicado, reutiliza una sola pestaña para todos los contactos, espera a que cada chat cargue de verdad, detecta números inválidos, pulsa el botón de enviar y verifica que el mensaje salió. Tiempos de espera configurables, duración estimada, pausar/reanudar, detener y registro de actividad en vivo.
- **Reportes**: desde el registro de actividad puedes exportar un CSV **sin números de teléfono** (hora, nombre, estado y detalle) para compartirlo de forma segura.
- La lógica de envío está en `whatsapp/enviador.py` y `whatsapp/navegador.py`, el servidor Flask en `whatsapp/app.py` y la interfaz en `whatsapp/templates/` y `whatsapp/static/`.

## Requisitos e instalación

Usa Python 3.11 o superior. Desde la raíz del proyecto:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m playwright install chromium
```

> Nota: la carpeta `whatsapp/` contiene un entorno virtual antiguo creado con Python 3.11 que puede dejar de funcionar si esa instalación de Python ya no existe. Por eso se recomienda crear `.venv` en la raíz (ignorado por Git).

## Cómo usar

1. Inicia la interfaz (abre el navegador automáticamente):

   ```powershell
   .\iniciar.bat
   ```

   o directamente:

   ```powershell
   .\.venv\Scripts\python.exe whatsapp\app.py
   ```

   Opciones: `--puerto 5055`, `--sin-navegador`.

2. Revisa los contactos y, si quieres, sube otro archivo o cambia las columnas.
3. Escribe el mensaje y usa las variables disponibles.
4. Prueba primero en **Simulación**.
5. Para el **envío real**: al confirmar se abre una ventana de Chromium con un perfil propio (carpeta `whatsapp/.perfil_navegador/`, ignorada por Git). La primera vez verás el código QR de WhatsApp Web: escanéalo desde tu teléfono. En los siguientes envíos la sesión ya estará iniciada. El proceso:

   - reutiliza una sola pestaña para todos los contactos;
   - espera a que el chat esté listo (hasta el tiempo de «Carga máxima del chat»);
   - avisa si WhatsApp indica que un número no es válido o no tiene cuenta y continúa con el siguiente;
   - pulsa el botón real de enviar y comprueba que el mensaje salió antes de marcarlo como enviado;
   - permite pausar, reanudar o detener en cualquier momento.

   **No cierres la ventana de Chromium mientras el envío esté activo.**

> `whatsapp/sender.py` se conserva como script original basado en `pyautogui` y no se usa desde la interfaz.

## Seguridad y privacidad

- **Solo local**: el servidor escucha en `127.0.0.1` y rechaza peticiones con un `Host` u `Origin` que no sea `127.0.0.1`/`localhost`.
- **Token de sesión**: al arrancar se genera un token aleatorio que se inyecta en la página; todas las rutas `/api/*` exigen el encabezado `X-App-Token`. Otra web abierta en el navegador no puede leer la página ni invocar la API. Al reiniciar el servidor el token cambia (recarga la página si ves un error de token).
- **Datos personales**: `whatsapp/Data/` está en `.gitignore`, excepto `ejemplo.xlsx` (datos ficticios). No subas tu Excel real al repositorio.
- **Consentimiento**: la interfaz muestra un aviso de envío responsable y la confirmación del envío real exige contar con el consentimiento de los destinatarios. Gestiona las bajas desde la tabla de contactos.
- **Reportes**: por defecto se exportan sin teléfonos. La API también admite `{"incluir_telefonos": true}` si necesitas el reporte interno completo.

## Estructura

```
README.md
requirements.txt
iniciar.bat
whatsapp/
  app.py              # Servidor Flask y API
  enviador.py         # Lógica de contactos, mensajes, bajas, reportes y envío
  navegador.py        # Motor de envío real con Playwright
  templates/index.html
  static/estilos.css
  static/app.js
  static/fuentes.css
  static/fonts/
  sender.py           # Script original (se mantiene)
  Data/principal.xlsx # Base local real (ignorada por Git)
  Data/ejemplo.xlsx   # Base ficticia de ejemplo
  Data/bajas.json     # Lista local de bajas (se crea al usarla; ignorada por Git)
```

## API local (resumen)

Todas las rutas `/api/*` requieren el encabezado `X-App-Token` con el token de la página.

| Método | Ruta | Descripción |
| --- | --- | --- |
| GET | `/api/inicial` | Contactos, bajas, mapeo, mensaje y demoras por defecto, estado del trabajo y límites |
| POST | `/api/contactos/cargar` | Sube un Excel/CSV (`archivo`) |
| POST | `/api/contactos/mapear` | Cambia columnas `{nombre, telefono}` |
| POST | `/api/contactos/restaurar` | Recarga `principal.xlsx` (o `ejemplo.xlsx` si no existe) |
| POST | `/api/bajas` | Marca un teléfono como baja `{telefono, nombre}` |
| POST | `/api/bajas/quitar` | Quita un teléfono de bajas `{telefono}` |
| POST | `/api/enviar` | Inicia envío `{ids, mensaje, demoras, simulacion}` |
| GET | `/api/estado` | Estado, progreso, resultados y registro |
| POST | `/api/pausar` / `/api/reanudar` / `/api/detener` | Control del envío |
| POST | `/api/reporte` | Descarga CSV de resultados `{incluir_telefonos}` (por defecto `false`) |
