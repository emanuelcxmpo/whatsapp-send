/* WhatsApp Send · Lógica de la interfaz */
(() => {
  'use strict';

  const STORAGE_KEY = 'whatsapp-send-ui-v1';
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));
  const APP_TOKEN = ($('meta[name="app-token"]') || {}).content || '';

  const el = {
    sideStatus: $('#side-status'),
    sideStatusText: $('#side-status-text'),
    navItems: $$('.nav-item'),
    navContactosCount: $('#nav-contactos-count'),
    modePill: $('#mode-pill'),
    modePillText: $('#mode-pill-text'),

    statTotal: $('#stat-total'),
    statTotalSub: $('#stat-total-sub'),
    statSeleccionados: $('#stat-seleccionados'),
    statSeleccionadosSub: $('#stat-seleccionados-sub'),
    statEnviadosLabel: $('#stat-enviados-label'),
    statEnviados: $('#stat-enviados'),
    statEnviadosSub: $('#stat-enviados-sub'),
    statTiempo: $('#stat-tiempo'),
    statTiempoSub: $('#stat-tiempo-sub'),

    seccionContactos: $('#seccion-contactos'),
    archivoInfo: $('#archivo-info'),
    dropOverlay: $('#drop-overlay'),
    btnSubir: $('#btn-subir'),
    btnRestaurar: $('#btn-restaurar'),
    inputArchivo: $('#input-archivo'),
    buscador: $('#buscador'),
    btnTodos: $('#btn-todos'),
    btnNinguno: $('#btn-ninguno'),
    checkTodos: $('#check-todos'),
    tabla: $('#tabla-contactos'),
    contactosVacios: $('#contactos-vacios'),
    vaciosTitulo: $('#vacios-titulo'),
    vaciosTexto: $('#vacios-texto'),
    mappingBar: $('#mapping-bar'),
    selColNombre: $('#sel-col-nombre'),
    selColTelefono: $('#sel-col-telefono'),

    variables: $('#variables'),
    chips: $$('.chip'),
    btnRestaurarMensaje: $('#btn-restaurar-mensaje'),
    mensaje: $('#mensaje'),
    charCount: $('#char-count'),
    lineCount: $('#line-count'),
    previewAvatar: $('#preview-avatar'),
    previewNombre: $('#preview-nombre'),
    previewTelefono: $('#preview-telefono'),
    previewMensaje: $('#preview-mensaje'),

    segmented: $('#segmented'),
    segBtns: $$('.seg-btn'),
    avisoReal: $('#aviso-real'),
    demoraCarga: $('#demora-carga'),
    demoraEnvio: $('#demora-envio'),
    demoraCierre: $('#demora-cierre'),
    demoraEntre: $('#demora-entre'),
    resumenDestinatarios: $('#resumen-destinatarios'),
    resumenPorContacto: $('#resumen-por-contacto'),
    resumenDuracion: $('#resumen-duracion'),
    accionesInactivas: $('#acciones-inactivas'),
    accionesActivas: $('#acciones-activas'),
    btnIniciar: $('#btn-iniciar'),
    btnIniciarTexto: $('#btn-iniciar-texto'),
    btnPausar: $('#btn-pausar'),
    btnPausarTexto: $('#btn-pausar-texto'),
    btnDetener: $('#btn-detener'),
    progressPanel: $('#progress-panel'),
    progressTrack: $('#progress-track'),
    progressFill: $('#progress-fill'),
    progressStateText: $('#progress-state-text'),
    progressCount: $('#progress-count'),
    progressCurrent: $('#progress-current'),
    logPanel: $('#log-panel'),
    logBody: $('#log-body'),
    btnExportar: $('#btn-exportar'),

    toasts: $('#toasts'),
    modal: $('#modal-confirmar'),
    modalDestinatarios: $('#modal-destinatarios'),
    modalDuracion: $('#modal-duracion'),
    modalConfirmo: $('#modal-confirmo'),
    btnConfirmarEnvio: $('#btn-confirmar-envio'),
  };

  const state = {
    contactos: [],
    seleccionados: new Set(),
    columnas: [],
    mapeo: { nombre: null, telefono: null },
    archivo: '',
    mensajePorDefecto: '',
    demorasPorDefecto: { carga: 10, envio: 5, cierre: 5, entre: 1 },
    mensaje: '',
    simulacion: true,
    trabajo: null,
    filtro: '',
    pollTimer: null,
    modalPayload: null,
    guardarTimer: null,
    dragDepth: 0,
    reporteExportando: false,
  };

  // ---------------------------------------------------------------------
  // Utilidades
  // ---------------------------------------------------------------------
  const numero = new Intl.NumberFormat('es');

  function escapeHtml(valor) {
    return String(valor ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function normalizarTexto(texto) {
    return String(texto ?? '')
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '')
      .toLowerCase()
      .trim();
  }

  function iniciales(nombre) {
    const partes = String(nombre || '').trim().split(/\s+/).filter(Boolean);
    if (!partes.length) return '?';
    return partes.slice(0, 2).map((p) => Array.from(p)[0] || '').join('').toUpperCase();
  }

  function fmtDuracion(segundos) {
    const total = Math.max(0, Math.round(segundos));
    if (total < 60) return `${total} s`;
    const horas = Math.floor(total / 3600);
    const minutos = Math.floor((total % 3600) / 60);
    const seg = total % 60;
    if (horas > 0) return `${horas} h ${String(minutos).padStart(2, '0')} min`;
    return seg > 0 ? `${minutos} min ${String(seg).padStart(2, '0')} s` : `${minutos} min`;
  }

  function fmtSegundos(valor) {
    const redondeado = Math.round(valor * 10) / 10;
    return `${Number.isInteger(redondeado) ? redondeado : redondeado.toFixed(1)} s`;
  }

  function plural(cantidad, singular, pluralForma) {
    return `${numero.format(cantidad)} ${cantidad === 1 ? singular : pluralForma}`;
  }

  function personalizar(plantilla, contacto) {
    const nombre = String(contacto.nombre || '').trim() || 'amig@';
    const valores = {
      nombre,
      primer_nombre: nombre.split(/\s+/)[0],
      telefono: String(contacto.telefono || ''),
    };
    return String(plantilla).replace(/\{([a-zA-Z_]+)\}/g, (coincidencia, clave) => {
      const k = clave.toLowerCase();
      return Object.prototype.hasOwnProperty.call(valores, k) ? valores[k] : coincidencia;
    });
  }

  async function api(url, opciones = {}) {
    const cabeceras = new Headers(opciones.headers || {});
    cabeceras.set('X-App-Token', APP_TOKEN);
    let respuesta;
    try {
      respuesta = await fetch(url, { ...opciones, headers: cabeceras });
    } catch (error) {
      throw new Error('No se pudo conectar con el servidor local. ¿Sigue en ejecución?');
    }
    let datos = null;
    try {
      datos = await respuesta.json();
    } catch (error) {
      datos = null;
    }
    if (!respuesta.ok) {
      throw new Error((datos && datos.error) || `Error del servidor (${respuesta.status}).`);
    }
    return datos;
  }

  // ---------------------------------------------------------------------
  // Toasts
  // ---------------------------------------------------------------------
  const ICONO_TOAST = { success: 'i-check', error: 'i-alert', warning: 'i-alert', info: 'i-info' };

  function mostrarToast(mensaje, tipo = 'info', duracion = 4200) {
    const toast = document.createElement('div');
    toast.className = `toast ${tipo}`;
    toast.setAttribute('role', tipo === 'error' ? 'alert' : 'status');
    const icono = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    icono.setAttribute('class', 'ico');
    const use = document.createElementNS('http://www.w3.org/2000/svg', 'use');
    use.setAttribute('href', `#${ICONO_TOAST[tipo] || 'i-info'}`);
    icono.appendChild(use);
    const texto = document.createElement('span');
    texto.textContent = mensaje;
    const cerrar = document.createElement('button');
    cerrar.type = 'button';
    cerrar.setAttribute('aria-label', 'Cerrar notificación');
    cerrar.textContent = '×';
    const quitar = () => {
      if (!toast.isConnected) return;
      toast.classList.add('saliendo');
      setTimeout(() => toast.remove(), 220);
    };
    cerrar.addEventListener('click', quitar);
    toast.append(icono, texto, cerrar);
    el.toasts.appendChild(toast);
    if (duracion > 0) setTimeout(quitar, duracion);
  }

  // ---------------------------------------------------------------------
  // Configuración persistente
  // ---------------------------------------------------------------------
  function leerGuardado() {
    try {
      return JSON.parse(localStorage.getItem(STORAGE_KEY) || 'null');
    } catch (error) {
      return null;
    }
  }

  function guardarConfigDiferida() {
    clearTimeout(state.guardarTimer);
    state.guardarTimer = setTimeout(guardarConfig, 250);
  }

  function guardarConfig() {
    const datos = {
      mensaje: state.mensaje,
      demoras: leerDemoras(),
      simulacion: state.simulacion,
    };
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(datos));
    } catch (error) {
      /* almacenamiento no disponible: se ignora */
    }
  }

  function clampDemora(valor, respaldo) {
    let n = Number(valor);
    if (!Number.isFinite(n)) n = respaldo;
    return Math.min(120, Math.max(0, Math.round(n * 100) / 100));
  }

  function leerDemoras() {
    return {
      carga: clampDemora(el.demoraCarga.value, state.demorasPorDefecto.carga),
      envio: clampDemora(el.demoraEnvio.value, state.demorasPorDefecto.envio),
      cierre: clampDemora(el.demoraCierre.value, state.demorasPorDefecto.cierre),
      entre: clampDemora(el.demoraEntre.value, state.demorasPorDefecto.entre),
    };
  }

  // ---------------------------------------------------------------------
  // Estado de contactos
  // ---------------------------------------------------------------------
  function ocupado() {
    const t = state.trabajo;
    return !!t && (t.estado === 'ejecutando' || t.estado === 'pausado');
  }

  function contactoPorId(id) {
    return state.contactos.find((c) => c.id === id);
  }

  function aplicarContactos(datos, opciones = {}) {
    const conservarSeleccion = !!opciones.conservarSeleccion;
    const seleccionPrevia = state.seleccionados;
    state.contactos = Array.isArray(datos.contactos) ? datos.contactos : [];
    state.columnas = Array.isArray(datos.columnas) ? datos.columnas : [];
    state.mapeo = datos.mapeo || { nombre: null, telefono: null };
    state.archivo = datos.archivo || '';
    const validos = new Set(state.contactos.filter((c) => c.valido).map((c) => c.id));
    if (conservarSeleccion) {
      state.seleccionados = new Set(Array.from(seleccionPrevia).filter((id) => validos.has(id)));
    } else {
      state.seleccionados = validos;
      state.filtro = '';
      el.buscador.value = '';
    }
    poblarSelectsMapeo();
    renderTodo();
    aplicarBloqueo();
  }

  function poblarSelectsMapeo() {
    const opciones = state.columnas
      .map((col) => `<option value="${escapeHtml(col)}">${escapeHtml(col)}</option>`)
      .join('');
    el.selColNombre.innerHTML = opciones;
    el.selColTelefono.innerHTML = opciones;
    if (state.mapeo.nombre) el.selColNombre.value = state.mapeo.nombre;
    if (state.mapeo.telefono) el.selColTelefono.value = state.mapeo.telefono;
    el.mappingBar.hidden = state.columnas.length === 0;
  }

  function contactosVisibles() {
    const consulta = normalizarTexto(state.filtro);
    if (!consulta) return state.contactos;
    const digitos = consulta.replace(/\D/g, '');
    return state.contactos.filter((c) => {
      const nombre = normalizarTexto(c.nombre);
      if (nombre.includes(consulta)) return true;
      if (digitos && c.telefono.includes(digitos)) return true;
      return c.telefono.includes(consulta);
    });
  }

  function renderContactos() {
    const visibles = contactosVisibles();
    const bloqueado = ocupado();
    const filas = visibles.map((c) => {
      const seleccionado = state.seleccionados.has(c.id);
      const clases = [
        seleccionado ? 'selected' : '',
        c.valido ? '' : 'invalid',
        c.en_baja ? 'en-baja' : '',
      ].filter(Boolean).join(' ');
      let estado;
      if (c.en_baja) {
        estado = '<span class="badge warn" title="Este contacto pidió no recibir mensajes">En baja</span>';
      } else if (c.valido) {
        estado = '<span class="badge ok">Válido</span>';
      } else {
        estado = `<span class="badge warn" title="${escapeHtml(c.motivo || 'Revisar número')}">Revisar</span>`;
      }
      const accion = c.telefono
        ? `<button type="button" class="btn-baja${c.en_baja ? ' quitar' : ''}" data-accion="${c.en_baja ? 'quitar' : 'baja'}" ${bloqueado ? 'disabled' : ''} title="${c.en_baja ? 'Quitar de la lista de bajas' : 'Marcar como baja: no se enviará a este número'}">${c.en_baja ? 'Reactivar' : 'Baja'}</button>`
        : '<span class="muted-dash">—</span>';
      return `
        <tr data-id="${c.id}" class="${clases}">
          <td class="col-check">
            <input type="checkbox" class="row-check" ${seleccionado ? 'checked' : ''} ${(!c.valido || bloqueado) ? 'disabled' : ''} aria-label="Seleccionar ${escapeHtml(c.nombre || 'contacto sin nombre')}">
          </td>
          <td>
            <div class="contact-cell">
              <span class="avatar tone-${c.id % 6}" aria-hidden="true">${escapeHtml(iniciales(c.nombre))}</span>
              <span class="contact-name" title="${escapeHtml(c.nombre)}">${escapeHtml(c.nombre || 'Sin nombre')}</span>
            </div>
          </td>
          <td><span class="contact-phone">${c.telefono ? `+${escapeHtml(c.telefono)}` : '—'}</span></td>
          <td>${estado}</td>
          <td class="col-acciones">${accion}</td>
        </tr>`;
    }).join('');

    el.tabla.innerHTML = filas;

    if (!state.contactos.length) {
      el.contactosVacios.hidden = false;
      el.vaciosTitulo.textContent = 'No hay contactos cargados';
      el.vaciosTexto.textContent = 'Sube un archivo de Excel o CSV, o arrástralo hasta aquí para comenzar.';
    } else if (!visibles.length) {
      el.contactosVacios.hidden = false;
      el.vaciosTitulo.textContent = 'Sin coincidencias';
      el.vaciosTexto.textContent = `No se encontraron contactos para «${state.filtro}». Prueba con otro nombre o número.`;
    } else {
      el.contactosVacios.hidden = true;
    }

    actualizarCheckTodos(visibles, bloqueado);
  }

  function actualizarCheckTodos(visibles = contactosVisibles(), bloqueado = ocupado()) {
    const validos = visibles.filter((c) => c.valido);
    const marcados = validos.filter((c) => state.seleccionados.has(c.id)).length;
    el.checkTodos.disabled = bloqueado || validos.length === 0;
    el.checkTodos.checked = validos.length > 0 && marcados === validos.length;
    el.checkTodos.indeterminate = marcados > 0 && marcados < validos.length;
  }

  function actualizarFila(id) {
    const fila = el.tabla.querySelector(`tr[data-id="${id}"]`);
    if (!fila) return;
    const seleccionado = state.seleccionados.has(id);
    fila.classList.toggle('selected', seleccionado);
    const check = fila.querySelector('.row-check');
    if (check) check.checked = seleccionado;
  }

  function toggleSeleccion(contacto) {
    if (!contacto || !contacto.valido || ocupado()) return;
    if (state.seleccionados.has(contacto.id)) state.seleccionados.delete(contacto.id);
    else state.seleccionados.add(contacto.id);
    actualizarFila(contacto.id);
    actualizarSeleccionUI();
  }

  function seleccionarTodos(visiblesSolamente) {
    if (ocupado()) return;
    const universo = visiblesSolamente ? contactosVisibles() : state.contactos;
    let cambiados = false;
    universo.forEach((c) => {
      if (!c.valido) return;
      if (!state.seleccionados.has(c.id)) {
        state.seleccionados.add(c.id);
        cambiados = true;
      }
    });
    if (cambiados) renderContactos();
    actualizarSeleccionUI();
  }

  function quitarTodos() {
    if (ocupado()) return;
    if (!state.seleccionados.size) return;
    state.seleccionados.clear();
    renderContactos();
    actualizarSeleccionUI();
  }

  function actualizarSeleccionUI() {
    renderStats();
    renderResumen();
    renderPreview();
    actualizarBotones();
    actualizarCheckTodos();
  }

  // ---------------------------------------------------------------------
  // Carga de archivos y mapeo
  // ---------------------------------------------------------------------
  async function subirArchivo(archivo) {
    if (!archivo) return;
    if (ocupado()) {
      mostrarToast('Espera a que termine el envío para cambiar los contactos.', 'warning');
      return;
    }
    const nombre = String(archivo.name || '');
    if (!/\.(xlsx|xlsm|csv)$/i.test(nombre)) {
      mostrarToast('Formato no soportado. Usa un archivo .xlsx, .xlsm o .csv.', 'error');
      return;
    }
    const formData = new FormData();
    formData.append('archivo', archivo);
    el.btnSubir.disabled = true;
    try {
      const datos = await api('/api/contactos/cargar', { method: 'POST', body: formData });
      aplicarContactos(datos);
      mostrarToast(`Se cargaron ${plural(state.contactos.length, 'contacto', 'contactos')} desde ${datos.archivo}.`, 'success');
    } catch (error) {
      mostrarToast(error.message, 'error', 6500);
    } finally {
      aplicarBloqueo();
      el.inputArchivo.value = '';
    }
  }

  async function restaurarPrincipal() {
    if (ocupado()) return;
    try {
      const datos = await api('/api/contactos/restaurar', { method: 'POST' });
      aplicarContactos(datos);
      mostrarToast(`Se restauró la base principal (${plural(state.contactos.length, 'contacto', 'contactos')}).`, 'success');
    } catch (error) {
      mostrarToast(error.message, 'error', 6500);
    }
  }

  async function cambiarMapeo() {
    if (ocupado()) return;
    const nombre = el.selColNombre.value;
    const telefono = el.selColTelefono.value;
    if (!nombre || !telefono) return;
    try {
      const datos = await api('/api/contactos/mapear', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ nombre, telefono }),
      });
      aplicarContactos(datos);
      mostrarToast('Columnas actualizadas. Se seleccionaron los contactos válidos.', 'success');
    } catch (error) {
      mostrarToast(error.message, 'error', 6000);
      poblarSelectsMapeo();
    }
  }

  function aplicarBloqueo() {
    const bloqueado = ocupado();
    el.btnSubir.disabled = bloqueado;
    el.btnRestaurar.disabled = bloqueado;
    el.inputArchivo.disabled = bloqueado;
    el.btnTodos.disabled = bloqueado;
    el.btnNinguno.disabled = bloqueado;
    el.buscador.disabled = bloqueado;
    el.selColNombre.disabled = bloqueado;
    el.selColTelefono.disabled = bloqueado;
    el.segBtns.forEach((btn) => { btn.disabled = bloqueado; });
    [el.demoraCarga, el.demoraEnvio, el.demoraCierre, el.demoraEntre].forEach((input) => {
      input.disabled = bloqueado;
    });
    el.mensaje.readOnly = bloqueado;
    el.chips.forEach((chip) => { chip.disabled = bloqueado; });
    el.btnRestaurarMensaje.disabled = bloqueado;
    renderContactos();
  }

  // ---------------------------------------------------------------------
  // Mensaje y vista previa
  // ---------------------------------------------------------------------
  function contactoDeEjemplo() {
    return { nombre: 'María Fernanda López', telefono: '573001234567' };
  }

  function contactoParaPreview() {
    for (const contacto of state.contactos) {
      if (state.seleccionados.has(contacto.id)) return contacto;
    }
    return contactoDeEjemplo();
  }

  function renderPreview() {
    const contacto = contactoParaPreview();
    el.previewAvatar.textContent = iniciales(contacto.nombre);
    el.previewNombre.textContent = contacto.nombre || 'Contacto sin nombre';
    el.previewTelefono.textContent = contacto.telefono ? `+${contacto.telefono}` : 'Sin teléfono';
    const mensaje = state.mensaje;
    if (mensaje.trim()) {
      el.previewMensaje.textContent = personalizar(mensaje, contacto);
      el.previewMensaje.classList.remove('placeholder');
    } else {
      el.previewMensaje.textContent = 'Escribe tu mensaje para ver la vista previa…';
      el.previewMensaje.classList.add('placeholder');
    }
    const caracteres = Array.from(mensaje).length;
    el.charCount.textContent = `${numero.format(caracteres)} ${caracteres === 1 ? 'carácter' : 'caracteres'}`;
    const lineas = mensaje ? mensaje.split('\n').length : 0;
    el.lineCount.textContent = `${numero.format(lineas)} ${lineas === 1 ? 'línea' : 'líneas'}`;
  }

  function onMensajeInput() {
    state.mensaje = el.mensaje.value;
    renderPreview();
    actualizarBotones();
    guardarConfigDiferida();
  }

  function insertarVariable(token) {
    if (ocupado()) return;
    const ta = el.mensaje;
    const inicio = ta.selectionStart ?? ta.value.length;
    const fin = ta.selectionEnd ?? ta.value.length;
    const antes = ta.value.slice(0, inicio);
    const despues = ta.value.slice(fin);
    ta.value = antes + token + despues;
    const pos = inicio + token.length;
    ta.focus();
    ta.setSelectionRange(pos, pos);
    onMensajeInput();
  }

  // ---------------------------------------------------------------------
  // Estadísticas, resumen y botones
  // ---------------------------------------------------------------------
  function renderStats() {
    const total = state.contactos.length;
    const validos = state.contactos.filter((c) => c.valido).length;
    const enBaja = state.contactos.filter((c) => c.en_baja).length;
    const invalidos = total - validos;
    const porRevisar = Math.max(0, invalidos - enBaja);
    el.statTotal.textContent = numero.format(total);
    el.navContactosCount.textContent = numero.format(total);
    if (!total) {
      el.statTotalSub.textContent = 'Sin archivo cargado';
      el.archivoInfo.textContent = 'Sin archivo cargado · sube un Excel o CSV';
    } else {
      const partesSub = [`${numero.format(validos)} listos para enviar`];
      if (enBaja > 0) partesSub.push(`${numero.format(enBaja)} en baja`);
      if (porRevisar > 0) partesSub.push(`${numero.format(porRevisar)} por revisar`);
      el.statTotalSub.textContent = partesSub.join(' · ');
      const partesInfo = [plural(total, 'contacto', 'contactos')];
      if (enBaja > 0) partesInfo.push(`${numero.format(enBaja)} en baja`);
      if (porRevisar > 0) partesInfo.push(`${numero.format(porRevisar)} por revisar`);
      el.archivoInfo.textContent = `${state.archivo} · ${partesInfo.join(' · ')}`;
    }

    const seleccionados = state.seleccionados.size;
    el.statSeleccionados.textContent = numero.format(seleccionados);
    el.statSeleccionadosSub.textContent = total ? `de ${numero.format(validos)} válidos` : 'Sin contactos';

    const trabajo = state.trabajo;
    const resumen = (trabajo && trabajo.resumen) || { enviados: 0, simulados: 0, errores: 0 };
    const esSimulacion = trabajo && trabajo.modo === 'simulacion';
    const procesados = resumen.enviados + resumen.simulados;
    el.statEnviadosLabel.textContent = esSimulacion ? 'Simulados' : 'Enviados';
    el.statEnviados.textContent = numero.format(procesados);
    if (!trabajo || trabajo.estado === 'inactivo') {
      el.statEnviadosSub.textContent = 'Sin envíos aún';
    } else if (resumen.errores > 0) {
      el.statEnviadosSub.textContent = `${plural(procesados, esSimulacion ? 'simulado' : 'enviado', esSimulacion ? 'simulados' : 'enviados')} · ${numero.format(resumen.errores)} con error`;
    } else {
      el.statEnviadosSub.textContent = `${plural(procesados, esSimulacion ? 'simulado' : 'enviado', esSimulacion ? 'simulados' : 'enviados')} · ${numero.format(resumen.errores)} errores`;
    }

    const demoras = leerDemoras();
    const porContacto = demoras.carga + demoras.envio + demoras.cierre + demoras.entre;
    el.statTiempo.textContent = fmtDuracion(seleccionados * porContacto);
    el.statTiempoSub.textContent = seleccionados ? `${fmtSegundos(porContacto)} por contacto` : 'Selecciona contactos';
  }

  function renderResumen() {
    const demoras = leerDemoras();
    const porContacto = demoras.carga + demoras.envio + demoras.cierre + demoras.entre;
    const cantidad = state.seleccionados.size;
    const total = cantidad * porContacto;
    el.resumenDestinatarios.textContent = plural(cantidad, 'contacto', 'contactos');
    el.resumenPorContacto.textContent = fmtSegundos(porContacto);
    el.resumenDuracion.textContent = fmtDuracion(total);
    el.modalDestinatarios.textContent = plural(cantidad, 'contacto', 'contactos');
    el.modalDuracion.textContent = fmtDuracion(total);
  }

  function actualizarBotones() {
    const bloqueado = ocupado();
    const sinMensaje = !state.mensaje.trim();
    el.btnIniciar.disabled = bloqueado || state.seleccionados.size === 0 || sinMensaje;
    el.btnIniciarTexto.textContent = state.simulacion ? 'Iniciar simulación' : 'Iniciar envío real';
  }

  function renderTodo() {
    renderContactos();
    renderStats();
    renderResumen();
    renderPreview();
    actualizarBotones();
  }

  function setModo(simulacion, persistir = true) {
    if (ocupado() && persistir) return;
    state.simulacion = !!simulacion;
    el.segmented.dataset.modo = state.simulacion ? 'simulacion' : 'real';
    el.segBtns.forEach((btn) => {
      const activo = (btn.dataset.modo === 'simulacion') === state.simulacion;
      btn.classList.toggle('active', activo);
      btn.setAttribute('aria-checked', activo ? 'true' : 'false');
    });
    el.avisoReal.hidden = state.simulacion;
    el.modePill.dataset.mode = state.simulacion ? 'simulacion' : 'real';
    const icono = el.modePill.querySelector('use');
    if (icono) icono.setAttribute('href', state.simulacion ? '#i-eye' : '#i-send');
    el.modePillText.textContent = state.simulacion ? 'Modo simulación' : 'Envío real';
    if (persistir) guardarConfig();
    actualizarBotones();
  }

  // ---------------------------------------------------------------------
  // Trabajo de envío: progreso, registro y polling
  // ---------------------------------------------------------------------
  function renderLogs(logs) {
    const lista = logs || [];
    const ultimo = lista[lista.length - 1];
    const clave = `${lista.length}|${ultimo ? `${ultimo.hora}|${ultimo.nivel}|${ultimo.mensaje}` : ''}`;
    if (clave === state.logKey) return;
    state.logKey = clave;
    const body = el.logBody;
    const cercaAbajo = body.scrollHeight - body.scrollTop - body.clientHeight < 48;
    body.innerHTML = lista.map((linea) => {
      const nivel = ['ok', 'error', 'warning', 'info'].includes(linea.nivel) ? linea.nivel : 'info';
      return `<div class="log-line ${nivel}"><span class="log-hora">${escapeHtml(linea.hora)}</span><span class="log-msg">${escapeHtml(linea.mensaje)}</span></div>`;
    }).join('');
    if (cercaAbajo || !state.logKeyAntes) body.scrollTop = body.scrollHeight;
    state.logKeyAntes = true;
  }

  function renderTrabajo() {
    const t = state.trabajo;
    const activo = ocupado();
    const estado = t ? t.estado : 'inactivo';

    // Acciones y estado lateral
    el.accionesInactivas.hidden = activo;
    el.accionesActivas.hidden = !activo;

    let estadoLateral = 'listo';
    let textoLateral = 'Listo para enviar';
    if (estado === 'ejecutando') {
      estadoLateral = 'ejecutando';
      textoLateral = t.deteniendo ? 'Deteniendo envío…' : (t.modo === 'simulacion' ? 'Simulación en curso' : 'Envío en curso');
    } else if (estado === 'pausado') {
      estadoLateral = 'pausado';
      textoLateral = 'Envío en pausa';
    } else if (estado === 'finalizado') {
      estadoLateral = 'finalizado';
      textoLateral = t.modo === 'simulacion' ? 'Simulación completada' : 'Envío completado';
      if (t.resumen && t.resumen.errores > 0) textoLateral += ' con errores';
    } else if (estado === 'detenido') {
      estadoLateral = 'pausado';
      textoLateral = 'Envío detenido';
    } else if (estado === 'error') {
      estadoLateral = 'error';
      textoLateral = 'Error en el envío';
    }
    el.sideStatus.dataset.state = estadoLateral;
    el.sideStatusText.textContent = textoLateral;

    // Botones de pausa / detener
    const pausado = estado === 'pausado';
    el.btnPausarTexto.textContent = pausado ? 'Reanudar' : 'Pausar';
    const iconoPausa = el.btnPausar.querySelector('use');
    if (iconoPausa) iconoPausa.setAttribute('href', pausado ? '#i-play' : '#i-pause');
    el.btnPausar.disabled = !!(t && t.deteniendo);
    el.btnDetener.disabled = !!(t && t.deteniendo);

    // Panel de progreso y registro
    if (!t || estado === 'inactivo') {
      el.progressPanel.hidden = true;
      el.logPanel.hidden = true;
      state.logKey = '';
      state.logKeyAntes = false;
      el.logBody.innerHTML = '';
    } else {
      el.progressPanel.hidden = false;
      const total = Number(t.total) || 0;
      const procesados = Number(t.procesados) || 0;
      const porcentaje = total ? Math.min(100, Math.round((procesados / total) * 100)) : 0;

      let etiqueta = 'Enviando…';
      if (estado === 'ejecutando') {
        if (t.deteniendo) etiqueta = 'Deteniendo…';
        else etiqueta = t.modo === 'simulacion' ? 'Simulando…' : 'Enviando…';
      } else if (estado === 'pausado') {
        etiqueta = 'En pausa';
      } else if (estado === 'finalizado') {
        etiqueta = t.modo === 'simulacion' ? 'Simulación completada' : 'Envío completado';
      } else if (estado === 'detenido') {
        etiqueta = 'Envío detenido';
      } else if (estado === 'error') {
        etiqueta = 'Error en el envío';
      }
      el.progressPanel.dataset.estado = estado;
      el.progressStateText.textContent = etiqueta;
      el.progressCount.textContent = `${numero.format(procesados)} / ${numero.format(total)}`;
      el.progressFill.style.width = `${porcentaje}%`;
      el.progressTrack.setAttribute('aria-valuenow', String(porcentaje));

      let actual = '—';
      if (estado === 'ejecutando' || estado === 'pausado') {
        if (t.contacto_actual) {
          const c = t.contacto_actual;
          actual = `Contacto ${c.posicion} de ${total}: ${c.nombre || 'Sin nombre'} · +${c.telefono}`;
        } else {
          actual = estado === 'pausado' ? 'En pausa' : 'Preparando el siguiente contacto…';
        }
      } else if (estado === 'finalizado') {
        actual = `Se procesaron ${numero.format(procesados)} de ${numero.format(total)} contactos.`;
      } else if (estado === 'detenido') {
        actual = `Se procesaron ${numero.format(procesados)} de ${numero.format(total)} contactos antes de detener.`;
      } else if (estado === 'error') {
        actual = t.error || 'Ocurrió un error inesperado.';
      }
      el.progressCurrent.textContent = actual;
      el.progressCurrent.title = actual;

      const logs = t.logs || [];
      el.logPanel.hidden = logs.length === 0;
      if (logs.length) renderLogs(logs);
    }

    const hayResultados = !!(t && Array.isArray(t.resultados) && t.resultados.length);
    if (el.btnExportar) {
      el.btnExportar.disabled = !hayResultados || state.reporteExportando;
    }

    // Bloqueo de controles solo cuando cambia el estado
    if (state.bloqueoAplicado !== activo) {
      state.bloqueoAplicado = activo;
      aplicarBloqueo();
    }

    renderStats();
    actualizarBotones();
  }

  function notificarFin(t) {
    if (!t) return;
    const resumen = t.resumen || { enviados: 0, simulados: 0, errores: 0 };
    if (t.estado === 'finalizado') {
      if (t.modo === 'simulacion') {
        mostrarToast(
          `Simulación completada: ${numero.format(resumen.simulados)} de ${numero.format(t.total)} contactos.`,
          resumen.errores ? 'warning' : 'success', 6000,
        );
      } else {
        const errores = resumen.errores ? `, ${numero.format(resumen.errores)} con error` : '';
        mostrarToast(
          `Envío finalizado: ${numero.format(resumen.enviados)} enviados${errores}.`,
          resumen.errores ? 'warning' : 'success', 6500,
        );
      }
    } else if (t.estado === 'detenido') {
      mostrarToast(
        `Envío detenido. Se procesaron ${numero.format(t.procesados)} de ${numero.format(t.total)} contactos.`,
        'warning', 5500,
      );
    } else if (t.estado === 'error') {
      mostrarToast(t.error || 'El envío terminó con un error.', 'error', 8000);
    }
  }

  function detenerPolling() {
    if (state.pollTimer) {
      clearInterval(state.pollTimer);
      state.pollTimer = null;
    }
  }

  function iniciarPolling() {
    detenerPolling();
    state.pollTimer = setInterval(consultarEstado, 800);
  }

  async function consultarEstado() {
    try {
      const estabaActivo = ocupado();
      const trabajo = await api('/api/estado');
      state.trabajo = trabajo;
      renderTrabajo();
      if (estabaActivo && !ocupado()) {
        detenerPolling();
        notificarFin(trabajo);
      }
    } catch (error) {
      /* error transitorio: se reintenta en el siguiente ciclo */
    }
  }

  // ---------------------------------------------------------------------
  // Bajas y reporte
  // ---------------------------------------------------------------------
  async function alternarBaja(contacto, accion) {
    if (ocupado()) return;
    const quitar = accion === 'quitar';
    try {
      const datos = await api(quitar ? '/api/bajas/quitar' : '/api/bajas', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ telefono: contacto.telefono, nombre: contacto.nombre }),
      });
      aplicarContactos(datos, { conservarSeleccion: true });
      const nombre = contacto.nombre || 'El contacto';
      mostrarToast(
        quitar
          ? `${nombre} se quitó de la lista de bajas.`
          : `${nombre} se marcó como baja y se excluirá de los envíos.`,
        quitar ? 'success' : 'warning',
        4500,
      );
    } catch (error) {
      mostrarToast(error.message, 'error', 6500);
    }
  }

  async function exportarReporte() {
    const t = state.trabajo;
    if (!t || !Array.isArray(t.resultados) || !t.resultados.length) {
      mostrarToast('Todavía no hay resultados para exportar.', 'warning');
      return;
    }
    state.reporteExportando = true;
    if (el.btnExportar) el.btnExportar.disabled = true;
    try {
      const respuesta = await fetch('/api/reporte', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-App-Token': APP_TOKEN },
        body: JSON.stringify({ incluir_telefonos: false }),
      });
      if (!respuesta.ok) {
        let detalle = `Error del servidor (${respuesta.status}).`;
        try {
          const datos = await respuesta.json();
          if (datos && datos.error) detalle = datos.error;
        } catch (error) {
          /* la respuesta de error no era JSON */
        }
        throw new Error(detalle);
      }
      const blob = await respuesta.blob();
      const disposicion = respuesta.headers.get('Content-Disposition') || '';
      const coincidencia = /filename="?([^";]+)"?/i.exec(disposicion);
      const nombre = coincidencia ? coincidencia[1] : 'reporte-whatsapp-sin-telefonos.csv';
      const url = URL.createObjectURL(blob);
      const enlace = document.createElement('a');
      enlace.href = url;
      enlace.download = nombre;
      document.body.appendChild(enlace);
      enlace.click();
      enlace.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1500);
      mostrarToast('Reporte exportado sin números de teléfono.', 'success', 4200);
    } catch (error) {
      const mensaje = error instanceof TypeError
        ? 'No se pudo conectar con el servidor local. ¿Sigue en ejecución?'
        : (error.message || 'No se pudo exportar el reporte.');
      mostrarToast(mensaje, 'error', 6500);
    } finally {
      state.reporteExportando = false;
      if (el.btnExportar) {
        el.btnExportar.disabled = !(state.trabajo && state.trabajo.resultados && state.trabajo.resultados.length);
      }
    }
  }

  // ---------------------------------------------------------------------
  // Iniciar, pausar y detener
  // ---------------------------------------------------------------------
  async function lanzarEnvio(ids, demoras, mensaje, simulacion) {
    try {
      const trabajo = await api('/api/enviar', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ids, mensaje, demoras, simulacion }),
      });
      state.trabajo = trabajo;
      renderTrabajo();
      mostrarToast(
        simulacion
          ? 'Simulación iniciada.'
          : 'Envío real iniciado. Sigue las indicaciones en la ventana de automatización.',
        simulacion ? 'info' : 'warning', 5000,
      );
      if (ocupado()) iniciarPolling();
      else notificarFin(trabajo);
      return true;
    } catch (error) {
      mostrarToast(error.message, 'error', 7000);
      return false;
    }
  }

  function abrirModal(payload) {
    state.modalPayload = payload;
    renderResumen();
    el.modalConfirmo.checked = false;
    el.btnConfirmarEnvio.disabled = true;
    el.modal.hidden = false;
    document.body.classList.add('modal-open');
    setTimeout(() => el.modalConfirmo.focus(), 40);
  }

  function cerrarModal() {
    if (el.modal.hidden) return;
    el.modal.hidden = true;
    document.body.classList.remove('modal-open');
    state.modalPayload = null;
    el.modalConfirmo.checked = false;
    el.btnConfirmarEnvio.disabled = true;
  }

  function iniciarEnvio() {
    if (ocupado()) return;
    if (!state.seleccionados.size) {
      mostrarToast('Selecciona al menos un contacto válido.', 'warning');
      return;
    }
    if (!state.mensaje.trim()) {
      mostrarToast('Escribe un mensaje antes de iniciar.', 'warning');
      return;
    }
    const demoras = leerDemoras();
    const ids = Array.from(state.seleccionados);
    if (state.simulacion) {
      lanzarEnvio(ids, demoras, state.mensaje, true);
    } else {
      abrirModal({ ids, demoras, mensaje: state.mensaje });
    }
  }

  async function confirmarEnvioReal() {
    if (!state.modalPayload || !el.modalConfirmo.checked) return;
    const payload = state.modalPayload;
    el.btnConfirmarEnvio.disabled = true;
    const ok = await lanzarEnvio(payload.ids, payload.demoras, payload.mensaje, false);
    if (ok) cerrarModal();
    else if (state.modalPayload) el.btnConfirmarEnvio.disabled = !el.modalConfirmo.checked;
  }

  async function alternarPausa() {
    const t = state.trabajo;
    if (!t || !ocupado()) return;
    const pausado = t.estado === 'pausado';
    el.btnPausar.disabled = true;
    try {
      const nuevo = await api(pausado ? '/api/reanudar' : '/api/pausar', { method: 'POST' });
      state.trabajo = nuevo;
      renderTrabajo();
      mostrarToast(
        pausado
          ? 'Envío reanudado.'
          : 'Envío pausado. Se detendrá en el próximo punto seguro.',
        'info', 3500,
      );
    } catch (error) {
      mostrarToast(error.message, 'error', 6000);
      renderTrabajo();
    }
  }

  async function detenerEnvio() {
    if (!ocupado()) return;
    el.btnPausar.disabled = true;
    el.btnDetener.disabled = true;
    try {
      const nuevo = await api('/api/detener', { method: 'POST' });
      state.trabajo = nuevo;
      renderTrabajo();
    } catch (error) {
      mostrarToast(error.message, 'error', 6000);
      renderTrabajo();
    }
  }

  // ---------------------------------------------------------------------
  // Eventos
  // ---------------------------------------------------------------------
  const CAMPOS_DEMORA = [
    [el.demoraCarga, 'carga'],
    [el.demoraEnvio, 'envio'],
    [el.demoraCierre, 'cierre'],
    [el.demoraEntre, 'entre'],
  ];

  function onDemorasInput() {
    renderResumen();
    renderStats();
    guardarConfigDiferida();
  }

  function onDemoraBlur(evento) {
    const entrada = evento.currentTarget;
    const par = CAMPOS_DEMORA.find(([campo]) => campo === entrada);
    if (par) entrada.value = leerDemoras()[par[1]];
    renderResumen();
    renderStats();
    guardarConfig();
  }

  function quitarVisibles() {
    if (ocupado()) return;
    contactosVisibles().forEach((c) => state.seleccionados.delete(c.id));
    renderContactos();
    actualizarSeleccionUI();
  }

  function conectarEventos() {
    el.btnSubir.addEventListener('click', () => el.inputArchivo.click());
    el.inputArchivo.addEventListener('change', () => {
      const archivo = el.inputArchivo.files && el.inputArchivo.files[0];
      if (archivo) subirArchivo(archivo);
    });
    el.btnRestaurar.addEventListener('click', restaurarPrincipal);
    el.selColNombre.addEventListener('change', cambiarMapeo);
    el.selColTelefono.addEventListener('change', cambiarMapeo);

    el.buscador.addEventListener('input', () => {
      state.filtro = el.buscador.value;
      renderContactos();
    });

    el.checkTodos.addEventListener('change', () => {
      if (el.checkTodos.checked) seleccionarTodos(true);
      else quitarVisibles();
    });
    el.btnTodos.addEventListener('click', () => seleccionarTodos(false));
    el.btnNinguno.addEventListener('click', quitarTodos);

    el.tabla.addEventListener('click', (evento) => {
      const fila = evento.target.closest('tr[data-id]');
      if (!fila) return;
      const contacto = contactoPorId(Number(fila.dataset.id));
      if (!contacto) return;
      const botonBaja = evento.target.closest('.btn-baja');
      if (botonBaja) {
        evento.preventDefault();
        alternarBaja(contacto, botonBaja.dataset.accion);
        return;
      }
      if (!contacto.valido) return;
      if (evento.target.matches('.row-check')) return;
      toggleSeleccion(contacto);
    });
    el.tabla.addEventListener('change', (evento) => {
      if (!evento.target.matches('.row-check')) return;
      const fila = evento.target.closest('tr[data-id]');
      if (!fila) return;
      const contacto = contactoPorId(Number(fila.dataset.id));
      if (!contacto || !contacto.valido || ocupado()) {
        evento.target.checked = !!contacto && state.seleccionados.has(contacto.id);
        return;
      }
      if (evento.target.checked) state.seleccionados.add(contacto.id);
      else state.seleccionados.delete(contacto.id);
      fila.classList.toggle('selected', evento.target.checked);
      actualizarSeleccionUI();
    });

    // Arrastrar y soltar archivos
    el.seccionContactos.addEventListener('dragenter', (evento) => {
      if (ocupado() || !evento.dataTransfer) return;
      evento.preventDefault();
      state.dragDepth += 1;
      el.seccionContactos.classList.add('dragging');
    });
    el.seccionContactos.addEventListener('dragover', (evento) => {
      if (ocupado()) return;
      evento.preventDefault();
      if (evento.dataTransfer) evento.dataTransfer.dropEffect = 'copy';
    });
    el.seccionContactos.addEventListener('dragleave', () => {
      state.dragDepth = Math.max(0, state.dragDepth - 1);
      if (state.dragDepth === 0) el.seccionContactos.classList.remove('dragging');
    });
    el.seccionContactos.addEventListener('drop', (evento) => {
      evento.preventDefault();
      state.dragDepth = 0;
      el.seccionContactos.classList.remove('dragging');
      const archivos = evento.dataTransfer && evento.dataTransfer.files;
      if (archivos && archivos.length) subirArchivo(archivos[0]);
    });
    ['dragover', 'drop'].forEach((nombre) => {
      window.addEventListener(nombre, (evento) => {
        if (!el.seccionContactos.contains(evento.target)) evento.preventDefault();
      });
    });

    // Mensaje
    el.variables.addEventListener('mousedown', (evento) => {
      if (evento.target.closest('.chip')) evento.preventDefault();
    });
    el.variables.addEventListener('click', (evento) => {
      const chip = evento.target.closest('.chip');
      if (chip) insertarVariable(chip.dataset.var || '');
    });
    el.btnRestaurarMensaje.addEventListener('click', () => {
      if (ocupado()) return;
      el.mensaje.value = state.mensajePorDefecto;
      onMensajeInput();
      mostrarToast('Se restauró el mensaje original.', 'info', 2600);
    });
    el.mensaje.addEventListener('input', onMensajeInput);

    // Modo y demoras
    el.segBtns.forEach((btn) => {
      btn.addEventListener('click', () => {
        if (ocupado()) return;
        setModo(btn.dataset.modo === 'simulacion');
      });
    });
    CAMPOS_DEMORA.forEach(([campo]) => {
      campo.addEventListener('input', onDemorasInput);
      campo.addEventListener('blur', onDemoraBlur);
      campo.addEventListener('keydown', (evento) => {
        if (evento.key === 'Enter') campo.blur();
      });
    });

    // Envío
    el.btnIniciar.addEventListener('click', iniciarEnvio);
    el.btnPausar.addEventListener('click', alternarPausa);
    el.btnDetener.addEventListener('click', detenerEnvio);
    if (el.btnExportar) el.btnExportar.addEventListener('click', exportarReporte);

    // Modal
    el.modal.addEventListener('click', (evento) => {
      if (evento.target.closest('[data-close-modal]')) cerrarModal();
    });
    el.modalConfirmo.addEventListener('change', () => {
      el.btnConfirmarEnvio.disabled = !el.modalConfirmo.checked || !state.modalPayload;
    });
    el.btnConfirmarEnvio.addEventListener('click', confirmarEnvioReal);
    document.addEventListener('keydown', (evento) => {
      if (evento.key === 'Escape' && !el.modal.hidden) cerrarModal();
    });

    // Navegación lateral activa
    if ('IntersectionObserver' in window) {
      const observador = new IntersectionObserver((entradas) => {
        entradas.forEach((entrada) => {
          if (!entrada.isIntersecting) return;
          el.navItems.forEach((item) => {
            item.classList.toggle('active', item.dataset.section === entrada.target.id);
          });
        });
      }, { rootMargin: '-20% 0px -55% 0px', threshold: 0 });
      ['seccion-contactos', 'seccion-mensaje', 'seccion-envio'].forEach((id) => {
        const nodo = document.getElementById(id);
        if (nodo) observador.observe(nodo);
      });
    }
  }

  // ---------------------------------------------------------------------
  // Inicio
  // ---------------------------------------------------------------------
  async function cargarInicial() {
    try {
      const datos = await api('/api/inicial');
      state.mensajePorDefecto = datos.mensaje_por_defecto || '';
      state.demorasPorDefecto = { ...state.demorasPorDefecto, ...(datos.demoras_por_defecto || {}) };
      const guardado = leerGuardado() || {};

      state.mensaje = typeof guardado.mensaje === 'string' ? guardado.mensaje : state.mensajePorDefecto;
      el.mensaje.value = state.mensaje;

      const demoras = { ...state.demorasPorDefecto, ...(guardado.demoras || {}) };
      el.demoraCarga.value = clampDemora(demoras.carga, state.demorasPorDefecto.carga);
      el.demoraEnvio.value = clampDemora(demoras.envio, state.demorasPorDefecto.envio);
      el.demoraCierre.value = clampDemora(demoras.cierre, state.demorasPorDefecto.cierre);
      el.demoraEntre.value = clampDemora(demoras.entre, state.demorasPorDefecto.entre);

      state.trabajo = datos.trabajo || null;
      const activoInicial = ocupado();
      state.simulacion = activoInicial
        ? state.trabajo.modo !== 'real'
        : guardado.simulacion !== false;
      setModo(state.simulacion, false);

      aplicarContactos(datos);
      state.bloqueoAplicado = activoInicial;
      renderTrabajo();

      if (datos.error_carga) mostrarToast(datos.error_carga, 'error', 7000);
      if (activoInicial) iniciarPolling();
    } catch (error) {
      mostrarToast(error.message, 'error', 8000);
      el.archivoInfo.textContent = 'No se pudo conectar con el servidor local.';
    }
  }

  conectarEventos();
  cargarInicial();
})();
