/* Proforma: ventana «Agregar producto». Carga el catálogo cada vez que se abre (así salen también los productos
   creados en «Administrar productos» en otra pestaña), filtra por texto y tipo, y agrega cada producto como una
   línea del detalle con su descripción, unidad y precio. Si el producto ya está, le suma la cantidad. */
(function () {
  "use strict";
  var bloque = document.querySelector("[data-lineas-proforma]");
  var dlg = document.getElementById("dlg-productos"), abrir = document.getElementById("abrir-productos");
  if (!bloque || !dlg || !abrir) return;
  var prefijo = bloque.dataset.formset, cuerpo = bloque.querySelector("[data-filas]");
  var total = document.getElementById("id_" + prefijo + "-TOTAL_FORMS");
  var plantilla = document.getElementById(prefijo + "-vacio");
  var zona = document.getElementById("resultado-productos"), buscar = document.getElementById("buscar-producto");
  var sin = document.getElementById("sin-productos"), estado = document.getElementById("productos-agregados");
  var sinLineas = bloque.querySelector("[data-sin-lineas]");
  var dinero = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
  var tipoFiltro = "", agregados = 0, pedido = 0;

  function filas() {
    return Array.prototype.filter.call(cuerpo.querySelectorAll("[data-fila]"), function (f) { return !f.hidden; });
  }
  function campo(fila, nombre) { return fila.querySelector('[name$="-' + nombre + '"]'); }
  function actualizarVacio() { sinLineas.hidden = filas().length > 0; }
  function recalcular() { bloque.dispatchEvent(new Event("input", { bubbles: true })); }  // formset.js recalcula el total

  function marcar() {
    var enProforma = filas().map(function (f) { return campo(f, "descripcion").value + "|" + campo(f, "precio_unitario").value; });
    zona.querySelectorAll("[data-producto]").forEach(function (li) {
      var k = li.dataset.descripcion + "|" + li.dataset.precio;
      li.querySelector("[data-agregado]").hidden = enProforma.indexOf(k) === -1;
    });
  }

  function filtrar() {
    var q = buscar.value.trim().toLowerCase(), items = zona.querySelectorAll("[data-producto]"), visibles = 0;
    items.forEach(function (li) {
      var ver = (!tipoFiltro || li.dataset.tipo === tipoFiltro) && (!q || li.dataset.buscar.indexOf(q) !== -1);
      li.hidden = !ver;
      if (ver) visibles++;
    });
    sin.hidden = !items.length || visibles > 0;
  }

  async function cargar() {
    var n = ++pedido, html = null;
    zona.innerHTML = '<p class="tenue">Cargando productos…</p>';
    try {
      var r = await fetch(zona.dataset.url);
      if (r.ok && !r.redirected) html = await r.text();  // redirigido = la sesión terminó
    } catch (e) { /* sin conexión */ }
    if (n !== pedido) return;
    zona.innerHTML = html === null
      ? '<p class="mensaje error">No se pudieron cargar los productos. Recarga la página e inténtalo otra vez.</p>' : html;
    filtrar();
    marcar();
  }

  function agregar(li) {
    var cantidad = li.querySelector('input[type="number"]');
    if (!cantidad.reportValidity()) return;
    var c = parseFloat(cantidad.value);
    var existente = filas().filter(function (f) {
      return campo(f, "descripcion").value === li.dataset.descripcion && campo(f, "precio_unitario").value === li.dataset.precio;
    })[0];
    if (existente) {
      var actual = parseFloat(campo(existente, "cantidad").value) || 0;
      campo(existente, "cantidad").value = Math.round((actual + c) * 100) / 100;
    } else {
      var i = parseInt(total.value, 10);
      cuerpo.insertAdjacentHTML("beforeend", plantilla.innerHTML.replace(/__prefix__/g, i));
      total.value = i + 1;
      var fila = cuerpo.lastElementChild;
      campo(fila, "tipo").value = li.dataset.tipo;
      campo(fila, "descripcion").value = li.dataset.descripcion;
      campo(fila, "unidad").value = li.dataset.unidad;
      campo(fila, "precio_unitario").value = li.dataset.precio;
      campo(fila, "cantidad").value = c;
      fila.querySelector('[data-ver="descripcion"]').textContent = li.dataset.descripcion;
      fila.querySelector('[data-ver="tipo"]').textContent = li.dataset.tipo === "MATERIAL" ? "Material" : "Mano de obra";
      fila.querySelector('[data-ver="unidad"]').textContent = li.dataset.unidad;
      fila.querySelector('[data-ver="precio"]').textContent = dinero.format(parseFloat(li.dataset.precio));
    }
    agregados++;
    estado.textContent = agregados + (agregados === 1 ? " producto agregado" : " productos agregados");
    cantidad.value = 1;
    recalcular();
    actualizarVacio();
    marcar();
  }

  abrir.addEventListener("click", function () {
    buscar.value = "";
    agregados = 0;
    estado.textContent = "";
    dlg.showModal();
    buscar.focus();
    cargar();
  });
  dlg.querySelectorAll("[data-cerrar]").forEach(function (b) { b.addEventListener("click", function () { dlg.close(); }); });
  dlg.addEventListener("click", function (e) {
    if (e.target === dlg) { dlg.close(); return; }
    var b = e.target.closest("[data-agregar-producto]");
    if (b) agregar(b.closest("[data-producto]"));
    var t = e.target.closest("[data-tipo-filtro]");
    if (t) {
      tipoFiltro = t.dataset.tipoFiltro;
      dlg.querySelectorAll("[data-tipo-filtro]").forEach(function (x) {
        x.classList.toggle("activo", x === t);
        x.setAttribute("aria-pressed", x === t ? "true" : "false");
      });
      filtrar();
    }
  });
  dlg.addEventListener("keydown", function (e) {  // Enter en la cantidad = Agregar
    if (e.key === "Enter" && e.target.matches('[data-producto] input[type="number"]')) {
      e.preventDefault();
      agregar(e.target.closest("[data-producto]"));
    }
  });
  buscar.addEventListener("input", filtrar);
  // Al quitar una línea (formset.js la oculta) se actualiza el aviso de «sin productos»
  bloque.addEventListener("click", function (e) { if (e.target.closest("[data-quitar]")) setTimeout(actualizarVacio); });
  actualizarVacio();
})();
