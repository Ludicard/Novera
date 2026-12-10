/* Factura: objetos como líneas (una por objeto), ventana «Seleccionar objetos» con el catálogo y, al guardar,
   pregunta si se guardan en el catálogo los objetos escritos a mano que aún no están. */
(function () {
  "use strict";
  var form = document.getElementById("factura-form");
  var bloque = form && form.querySelector("[data-objetos]");
  if (!bloque) return;
  var lista = bloque.querySelector("[data-lista-objetos]");
  var plantilla = bloque.querySelector("[data-plantilla-objeto]");
  var nombre = bloque.dataset.name;

  function clave(t) { return (t || "").split(/\s+/).filter(Boolean).join(" ").toLowerCase(); }
  function campos() { return Array.prototype.slice.call(lista.querySelectorAll('input[name="' + nombre + '"]')); }

  function agregarLinea(texto) {
    // Reutiliza una línea vacía si la hay
    var vacia = campos().filter(function (c) { return !c.value.trim(); })[0];
    if (!vacia) {
      lista.appendChild(plantilla.content.cloneNode(true));
      vacia = campos().pop();
    }
    vacia.value = texto || "";
    return vacia;
  }

  bloque.querySelector("[data-otro-objeto]").addEventListener("click", function () { agregarLinea("").focus(); });
  lista.addEventListener("click", function (e) {
    var b = e.target.closest("[data-quitar-objeto]");
    if (!b) return;
    var fila = b.closest(".objeto-fila");
    if (campos().length > 1) fila.remove();
    else fila.querySelector("input").value = "";  // siempre queda una línea para escribir
  });

  // ---- Ventana «Seleccionar objetos»
  var dlg = document.getElementById("dlg-objetos"), abrir = document.getElementById("abrir-objetos");
  if (dlg && abrir) {
    var buscar = document.getElementById("buscar-objeto"), sin = document.getElementById("sin-objetos");
    var items = Array.prototype.slice.call(dlg.querySelectorAll("[data-objeto-catalogo]"));
    var estado = document.getElementById("objetos-marcados"), boton = document.getElementById("agregar-objetos");

    function contar() {
      var n = dlg.querySelectorAll("[data-objeto-catalogo] input:checked:not(:disabled)").length;
      estado.textContent = n ? n + (n === 1 ? " seleccionado" : " seleccionados") : "";
      boton.disabled = !n;
    }
    function filtrar() {
      var q = clave(buscar.value), visibles = 0;
      items.forEach(function (li) {
        var ver = !q || li.dataset.buscar.indexOf(q) !== -1;
        li.hidden = !ver;
        if (ver) visibles++;
      });
      sin.hidden = !items.length || visibles > 0;
    }
    abrir.addEventListener("click", function () {
      var enFactura = campos().map(function (c) { return clave(c.value); });
      items.forEach(function (li) {
        var c = li.querySelector("input"), ya = enFactura.indexOf(clave(c.value)) !== -1;
        c.checked = ya; c.disabled = ya;
        li.querySelector("[data-ya]").hidden = !ya;
      });
      buscar.value = "";
      filtrar();
      contar();
      dlg.showModal();
      buscar.focus();
    });
    dlg.querySelector("[data-cerrar]").addEventListener("click", function () { dlg.close(); });
    dlg.addEventListener("click", function (e) { if (e.target === dlg) dlg.close(); });
    dlg.addEventListener("change", contar);
    buscar.addEventListener("input", filtrar);
    boton.addEventListener("click", function () {
      dlg.querySelectorAll("[data-objeto-catalogo] input:checked:not(:disabled)").forEach(function (c) { agregarLinea(c.value); });
      dlg.close();
    });
  }

  // ---- Al guardar: ¿guardar en el catálogo los objetos nuevos?
  var dlgNuevos = document.getElementById("dlg-objetos-nuevos"), datos = document.getElementById("objetos-conocidos");
  if (!dlgNuevos || !datos) return;
  var conocidos = JSON.parse(datos.textContent), listaNuevos = document.getElementById("lista-objetos-nuevos");
  var decidido = false, boton_envio = null;

  function nuevos() {
    var vistos = {}, salida = [];
    campos().forEach(function (c) {
      var t = c.value.trim().replace(/\s+/g, " "), k = clave(t);
      if (!k || vistos[k] || conocidos.indexOf(k) !== -1) return;
      if (c.value === c.defaultValue && c.defaultValue !== "" && form.dataset.editando === "1") return;  // ya estaba en la factura
      vistos[k] = true;
      salida.push(t);
    });
    return salida;
  }

  form.addEventListener("submit", function (e) {
    if (decidido) return;
    var textos = nuevos();
    if (!textos.length) return;
    e.preventDefault();
    boton_envio = e.submitter || null;  // «Guardar» o «Guardar y registrar otra»
    listaNuevos.innerHTML = "";
    textos.forEach(function (t) {
      var li = document.createElement("li"), label = document.createElement("label"), c = document.createElement("input");
      c.type = "checkbox"; c.checked = true; c.value = t;
      label.append(c, document.createTextNode(t));
      li.append(label);
      listaNuevos.append(li);
    });
    document.getElementById("titulo-objetos-nuevos").textContent =
      textos.length > 1 ? "¿Quieres guardar estos objetos?" : "¿Quieres guardar este objeto?";
    dlgNuevos.showModal();
    dlgNuevos.querySelector('[data-guardar-objetos="si"]').focus();
  });

  dlgNuevos.querySelectorAll("[data-guardar-objetos]").forEach(function (b) {
    b.addEventListener("click", function () {
      form.querySelectorAll('input[name="guardar_objeto"]').forEach(function (i) { i.remove(); });
      if (b.dataset.guardarObjetos === "si") {
        listaNuevos.querySelectorAll("input:checked").forEach(function (c) {
          var h = document.createElement("input");
          h.type = "hidden"; h.name = "guardar_objeto"; h.value = c.value;
          form.append(h);
        });
      }
      decidido = true;
      dlgNuevos.close();
      if (boton_envio) form.requestSubmit(boton_envio); else form.requestSubmit();
    });
  });
  window.addEventListener("pageshow", function () { decidido = false; });
})();
