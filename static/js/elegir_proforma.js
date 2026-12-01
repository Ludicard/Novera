/* Nueva orden de trabajo: ventana para elegir la proforma de la que se carga, con filtros. */
(function () {
  "use strict";
  var dlg = document.getElementById("dlg-proformas"), filtros = document.getElementById("filtros-proformas");
  var zona = document.getElementById("resultado-proformas"), orden = document.getElementById("form-orden");
  var pedido = 0, espera = null, escrito = false;

  async function cargar(pagina) {
    clearTimeout(espera);
    var n = ++pedido, datos = new URLSearchParams(new FormData(filtros));
    if (pagina) datos.set("page", pagina);
    var html = null;
    try {
      var r = await fetch(filtros.dataset.url + "?" + datos);
      if (r.ok && !r.redirected) html = await r.text();  // redirigido = la sesión terminó
    } catch (e) { /* sin conexión */ }
    if (n !== pedido) return;  // llegó tarde: ya hay otra búsqueda más nueva
    if (html === null) zona.innerHTML = '<p class="mensaje error">No se pudieron cargar las proformas. Recarga la página e inténtalo otra vez.</p>';
    else zona.innerHTML = html;
    if (pagina) zona.parentNode.scrollTop = 0;
  }

  document.getElementById("abrir-proformas").addEventListener("click", function () {
    dlg.showModal();
    filtros.q.focus();
    cargar();
  });
  dlg.querySelector("[data-cerrar]").addEventListener("click", function () { dlg.close(); });
  dlg.addEventListener("click", function (e) { if (e.target === dlg) dlg.close(); });
  filtros.addEventListener("submit", function (e) { e.preventDefault(); cargar(); });
  filtros.addEventListener("input", function () { clearTimeout(espera); espera = setTimeout(cargar, 250); });
  filtros.addEventListener("reset", function () {
    // «Limpiar» deja todo vacío, también el cliente propuesto al abrir
    setTimeout(function () { filtros.cliente.value = ""; cargar(); });
  });
  zona.addEventListener("click", function (e) {
    var b = e.target.closest("[data-pagina]");
    if (b) cargar(b.dataset.pagina);
  });
  // Elegir recarga el formulario: si ya se escribió algo, se avisa antes.
  orden.addEventListener("input", function () { escrito = true; });
  dlg.addEventListener("click", function (e) {
    if (!e.target.closest("[data-elegir]") || !escrito) return;
    if (!confirm("Se perderá lo que ya escribiste en la orden. ¿Continuar?")) e.preventDefault();
  });
})();
