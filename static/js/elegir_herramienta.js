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
