// Formulario de gasto: orden o gasto general, IVA y total en vivo, y alta rápida de proveedor.
(function () {
  "use strict";
  var form = document.getElementById("form-gasto");
  if (!form) return;
  var el = function (name) { return form.elements[name]; };
  var subtotal = el("subtotal"), pct = el("porcentaje_iva"), iva = el("iva");
  var dinero = function (n) { return "$" + n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 }); };

  // ¿A qué se carga?: la orden solo se pide si el gasto es de una orden de trabajo.
  var campoOrden = document.getElementById("campo-orden"), ayuda = document.getElementById("ayuda-general");
  var orden = el("orden");
  function destino() {
    var general = form.querySelector('[name="destino"]:checked');
    general = general && general.value === "general";
    campoOrden.hidden = general;
    ayuda.hidden = !general;
    orden.required = !general;
    var texto = campoOrden.querySelector(".combobox-texto");
    if (texto) texto.required = !general;
  }
  form.querySelectorAll('[name="destino"]').forEach(function (r) { r.addEventListener("change", destino); });

  // IVA: se calcula con el % elegido; con «Otro monto» se escribe a mano.
  function montos() {
    var s = parseFloat(subtotal.value) || 0;
    var manual = pct.value === "otro";
    iva.readOnly = !manual;
    if (!manual) iva.value = (Math.round(s * (parseFloat(pct.value) || 0)) / 100).toFixed(2);
    var i = parseFloat(iva.value) || 0;
    document.getElementById("r-subtotal").textContent = dinero(s);
    document.getElementById("r-iva").textContent = dinero(i);
    document.getElementById("r-total").textContent = dinero(Math.round((s + i) * 100) / 100);
  }
  subtotal.addEventListener("input", montos);
  iva.addEventListener("input", montos);
  pct.addEventListener("change", function () {
    montos();
    if (pct.value === "otro") { iva.focus(); iva.select(); }
  });

  // Proveedor nuevo sin salir del gasto
  var dlg = document.getElementById("dlg-proveedor"), fp = document.getElementById("form-proveedor");
  var err = document.getElementById("proveedor-errores"), proveedor = el("proveedor");
  document.getElementById("abrir-proveedor").addEventListener("click", function () {
    fp.reset(); err.hidden = true;
    var escrito = proveedor.parentNode.querySelector(".combobox-texto");
    if (escrito && !proveedor.value) fp.nombre.value = escrito.value.trim();
    dlg.showModal(); fp.nombre.focus();
  });
  dlg.querySelector("[data-cerrar]").addEventListener("click", function () { dlg.close(); });
  fp.addEventListener("submit", async function (e) {
    e.preventDefault();
    var r = await fetch(fp.dataset.url, { method: "POST", body: new FormData(fp) });
    var d = await r.json().catch(function () { return { errores: ["No se pudo guardar el proveedor."] }; });
    if (!r.ok) { err.textContent = (d.errores || []).join(" "); err.hidden = false; return; }
    proveedor.add(new Option(d.nombre, d.id, true, true));
    proveedor.dispatchEvent(new Event("change", { bubbles: true }));  // actualiza el buscador
    dlg.close();
  });

  destino();
  montos();
})();
