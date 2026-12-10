/* Orden de trabajo: ventana «Seleccionar herramienta». Cada herramienta del catálogo se agrega como una línea
   «Herramienta» de Materiales y herramientas, con su descripción, cantidad y unidad. */
(function () {
  "use strict";
  var dlg = document.getElementById("dlg-herramientas");
  var abrir = document.getElementById("abrir-herramientas");
  if (!dlg || !abrir) return;
  var bloque = document.querySelector('[data-formset="recursos"]');
  var buscar = document.getElementById("buscar-herramienta");
  var items = Array.prototype.slice.call(dlg.querySelectorAll("[data-herramienta]"));
  var sinResultados = document.getElementById("sin-herramientas");
  var estado = document.getElementById("herramientas-agregadas");
  var agregadas = 0;

  function filas() {
    return Array.prototype.filter.call(bloque.querySelectorAll("[data-fila]"), function (f) { return !f.hidden; });
  }
  function campo(fila, nombre) { return fila.querySelector('[name$="-' + nombre + '"]'); }
  function normal(t) { return (t || "").trim().toLowerCase(); }

  // Marca las herramientas que ya están en la orden.
  function marcar() {
    var enOrden = filas().map(function (f) { return normal((campo(f, "descripcion") || {}).value); });
    items.forEach(function (li) { li.querySelector("[data-ya]").hidden = enOrden.indexOf(normal(li.dataset.descripcion)) === -1; });
  }

  function filtrar() {
    var q = normal(buscar.value), visibles = 0;
    items.forEach(function (li) {
      var ver = !q || li.dataset.buscar.indexOf(q) !== -1;
      li.hidden = !ver;
      if (ver) visibles++;
    });
    sinResultados.hidden = !items.length || visibles > 0;
  }

  function agregar(li) {
    var cantidad = li.querySelector('input[type="number"]');
    if (!cantidad.reportValidity()) return;
    // Usa la línea vacía que trae el formulario, si la hay; si no, añade una nueva.
    var fila = filas().filter(function (f) { return f.dataset.existente !== "1" && !normal(campo(f, "descripcion").value); })[0];
    if (!fila) {
      bloque.querySelector("[data-agregar]").click();
      fila = filas().pop();
    }
    campo(fila, "tipo").value = "HERRAMIENTA";
    campo(fila, "descripcion").value = li.dataset.descripcion;
    campo(fila, "cantidad").value = cantidad.value;
    campo(fila, "unidad").value = li.dataset.unidad;
    fila.dispatchEvent(new Event("input", { bubbles: true }));  // cuenta como cambio en el formulario
    agregadas++;
    estado.textContent = agregadas + (agregadas === 1 ? " herramienta agregada" : " herramientas agregadas");
    cantidad.value = 1;
    marcar();
  }

  abrir.addEventListener("click", function () {
    buscar.value = "";
    agregadas = 0;
    estado.textContent = "";
    filtrar();
    marcar();
    dlg.showModal();
    buscar.focus();
  });
  dlg.querySelectorAll("[data-cerrar]").forEach(function (b) { b.addEventListener("click", function () { dlg.close(); }); });
  dlg.addEventListener("click", function (e) {
    if (e.target === dlg) { dlg.close(); return; }
    var b = e.target.closest("[data-agregar-herramienta]");
    if (b) agregar(b.closest("[data-herramienta]"));
  });
  dlg.addEventListener("keydown", function (e) {  // Enter en la cantidad = Agregar
    if (e.key === "Enter" && e.target.matches('[data-herramienta] input[type="number"]')) {
      e.preventDefault();
      agregar(e.target.closest("[data-herramienta]"));
    }
  });
  buscar.addEventListener("input", filtrar);
})();

/* Al guardar la orden: si hay líneas «Herramienta» escritas a mano que no están en el catálogo, se pregunta si se
   guardan. Las marcadas viajan como `guardar_herramienta` y el servidor las agrega a Administrar herramientas. */
(function () {
  "use strict";
  var form = document.getElementById("form-orden"), dlg = document.getElementById("dlg-herramientas-nuevas");
  var datos = document.getElementById("herramientas-conocidas");
  if (!form || !dlg || !datos) return;
  var conocidas = JSON.parse(datos.textContent), lista = document.getElementById("lista-herramientas-nuevas");
  var decidido = false;

  function clave(t) { return (t || "").split(/\s+/).filter(Boolean).join(" ").toLowerCase(); }

  // Herramientas nuevas o cambiadas en esta edición (las que ya estaban guardadas en la orden no se preguntan otra vez).
  function nuevas() {
    var vistas = {}, salida = [];
    form.querySelectorAll('[data-formset="recursos"] [data-fila]').forEach(function (fila) {
      if (fila.hidden) return;
      var tipo = fila.querySelector('[name$="-tipo"]'), d = fila.querySelector('[name$="-descripcion"]');
      if (!tipo || !d || tipo.value !== "HERRAMIENTA") return;
      var texto = d.value.trim().replace(/\s+/g, " "), k = clave(texto);
      if (!k || vistas[k] || conocidas.indexOf(k) !== -1) return;
      if (fila.dataset.existente === "1" && d.value === d.defaultValue) return;
      vistas[k] = true;
      salida.push(texto);
    });
    return salida;
  }

  form.addEventListener("submit", function (e) {
    if (decidido) return;
    var textos = nuevas();
    if (!textos.length) return;
    e.preventDefault();
    lista.innerHTML = "";
    textos.forEach(function (t) {
      var li = document.createElement("li"), label = document.createElement("label"), c = document.createElement("input");
      c.type = "checkbox"; c.checked = true; c.value = t;
      label.append(c, document.createTextNode(t));
      li.append(label);
      lista.append(li);
    });
    document.getElementById("titulo-herramientas-nuevas").textContent =
      textos.length > 1 ? "¿Quieres guardar estas herramientas?" : "¿Quieres guardar esta herramienta?";
    dlg.showModal();
    dlg.querySelector('[data-guardar-herramientas="si"]').focus();
  });

  dlg.querySelectorAll("[data-guardar-herramientas]").forEach(function (b) {
    b.addEventListener("click", function () {
      form.querySelectorAll('input[name="guardar_herramienta"]').forEach(function (i) { i.remove(); });
      if (b.dataset.guardarHerramientas === "si") {
        lista.querySelectorAll("input:checked").forEach(function (c) {
          var h = document.createElement("input");
          h.type = "hidden"; h.name = "guardar_herramienta"; h.value = c.value;
          form.append(h);
        });
      }
      decidido = true;
      dlg.close();
      form.requestSubmit();
    });
  });
  // Esc cierra el cuadro sin guardar la orden: se puede seguir editando.
  window.addEventListener("pageshow", function () { decidido = false; });
})();
