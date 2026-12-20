# WhatsApp Send

Interfaz web local para enviar mensajes personalizados por WhatsApp Web a partir de una base de contactos en Excel o CSV.

## ¿Qué incluye?

- **Contactos**: carga `whatsapp/Data/principal.xlsx` por defecto, permite subir `.xlsx`, `.xlsm` o `.csv` (o arrastrarlos), elegir qué columna corresponde a nombres y cuál a teléfono, buscar, revisar números inválidos y seleccionar destinatarios.
- **Mensaje**: editor con variables `{nombre}`, `{primer_nombre}` y `{telefono}`, contador de caracteres, vista previa estilo WhatsApp y mensaje original restaurable. Se guarda tu borrador en el navegador.
- **Envío**: modo **simulación** (no abre nada, ideal para probar) o **envío real** (abre pestañas de WhatsApp Web, pulsa `Enter` y cierra cada pestaña). Tiempos de espera configurables, duración estimada, pausar/reanudar, detener y registro de actividad en vivo.
- La lógica de envío está en `whatsapp/enviador.py`, el servidor Flask en `whatsapp/app.py` y la interfaz en `whatsapp/templates/` y `whatsapp/static/`.

## Requisitos e instalación

Usa Python 3.11 o superior. Desde la raíz del proyecto:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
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
5. Para el **envío real**: abre WhatsApp Web en tu navegador predeterminado e inicia sesión. Al confirmar, el proceso abre una pestaña por contacto, espera el tiempo configurado, pulsa `Enter`, espera y cierra la pestaña con `Ctrl+W`. **No uses el mouse ni el teclado mientras el envío esté activo.**

La interfaz solo escucha en `127.0.0.1` (tu equipo).

## Estructura

```
README.md
requirements.txt
iniciar.bat
whatsapp/
  app.py              # Servidor Flask y API
  enviador.py         # Lógica de contactos, mensajes y envío en segundo plano
  templates/index.html
  static/estilos.css
  static/app.js
  sender.py           # Script original (se mantiene)
  Data/principal.xlsx
```

## API local (resumen)

| Método | Ruta | Descripción |
| --- | --- | --- |
| GET | `/api/inicial` | Contactos, mapeo, mensaje y demoras por defecto, estado del trabajo |
| POST | `/api/contactos/cargar` | Sube un Excel/CSV (`archivo`) |
| POST | `/api/contactos/mapear` | Cambia columnas `{nombre, telefono}` |
| POST | `/api/contactos/restaurar` | Recarga `principal.xlsx` |
| POST | `/api/enviar` | Inicia envío `{ids, mensaje, demoras, simulacion}` |
| GET | `/api/estado` | Estado, progreso, resultados y registro |
| POST | `/api/pausar` / `/api/reanudar` / `/api/detener` | Control del envío |
