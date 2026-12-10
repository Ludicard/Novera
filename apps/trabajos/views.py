from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.db.models.functions import Coalesce
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST

from apps.clientes.models import Cliente
from apps.usuarios.permisos import requiere_rol
from apps.usuarios.roles import ADMINISTRADOR, MANAGER, ROLES, TECNICO

from .forms import FormaPagoForm, HerramientaForm, InformeForm, ProductoForm, LineasFormSet, OrdenForm, ProformaForm, RecursosFormSet, tecnicos
from .models import FormaPago, Herramienta, Informe, Producto, OrdenTrabajo, Proforma, Recurso

GESTION = (ADMINISTRADOR, MANAGER)

# Orden del listado de proformas: clave del parámetro ?orden= → (etiqueta, campos de order_by).
# Los números son PF-00001…, con ceros a la izquierda, así que ordenar el texto equivale a ordenar el número.
ORDEN_PROFORMAS = {
    "-numero": ("Número descendente", ["-numero"]),
    "numero": ("Número ascendente", ["numero"]),
    "-fecha": ("Fecha más reciente", ["-fecha", "-numero"]),
    "fecha": ("Fecha más antigua", ["fecha", "numero"]),
    "cliente": ("Cliente (A-Z)", [Coalesce("cliente__nombre", "cliente_nombre"), "-numero"]),
}


def _gestiona(request):
    return request.rol in GESTION


# ---------------------------------------------------------------- proformas


@requiere_rol(*GESTION)
def proformas(request):
    conteos = dict(Proforma.objects.values_list("estado").annotate(n=Count("id")))
    por_autorizar = conteos.get(Proforma.Estado.POR_AUTORIZAR, 0)
    defecto = Proforma.Estado.POR_AUTORIZAR if request.rol == MANAGER and por_autorizar else ""
    estado = request.GET.get("estado", defecto)
    q = request.GET.get("q", "").strip()
    qs = Proforma.objects.select_related("cliente", "autorizada_por").prefetch_related("lineas")
    if estado:
        qs = qs.filter(estado=estado)
    if q:
        qs = qs.filter(Q(numero__icontains=q) | Q(titulo__icontains=q) | Q(cliente__nombre__icontains=q)
                       | Q(cliente_nombre__icontains=q))
    orden = request.GET.get("orden", "")
    if orden not in ORDEN_PROFORMAS:
        orden = "-numero"
    qs = qs.order_by(*ORDEN_PROFORMAS[orden][1])
    orden_estados = [Proforma.Estado.POR_AUTORIZAR, Proforma.Estado.DEVUELTA, Proforma.Estado.AUTORIZADA,
                     Proforma.Estado.ENVIADA, Proforma.Estado.PROCESADA, Proforma.Estado.APROBADA, Proforma.Estado.RECHAZADA]
    pestanas = [("", "Todas", sum(conteos.values()))] + [
        (c, Proforma.Estado(c).label, conteos.get(c, 0)) for c in orden_estados
    ]
    pagina = Paginator(qs, 50).get_page(request.GET.get("page"))
    filtros = urlencode({k: v for k, v in {"estado": estado, "q": q, "orden": orden}.items() if v})
    return render(request, "trabajos/proformas.html", {
        "pagina": pagina, "estado": estado, "q": q, "pestanas": pestanas, "filtros": filtros,
        "orden": orden, "opciones_orden": [(k, v[0]) for k, v in ORDEN_PROFORMAS.items()],
    })


def _cliente_inicial(request):
    cliente = request.GET.get("cliente", "")
    if not cliente.isdigit():
        return None
    inicial = {"cliente": cliente}
    if request.GET.get("equipo", "").isdigit():
        inicial["equipos"] = [request.GET["equipo"]]
    return inicial


def _guardar_proforma(request, proforma=None):
    """Guardar = solicitar autorización al Manager. La que crea el Manager queda autorizada; si edita una que ya
    existía, queda por autorizar y la autoriza después desde su ficha."""
    autorizar = request.rol == MANAGER and proforma is None
    form = ProformaForm(request.POST or None, instance=proforma, initial=None if proforma else _cliente_inicial(request))
    lineas = LineasFormSet(request.POST or None, instance=form.instance, prefix="lineas")
    if request.method == "POST" and form.is_valid() and lineas.is_valid():
        with transaction.atomic():
            p = form.save(commit=False)
            if not p.pk:
                p.creado_por = request.user
            if autorizar:
                p.estado = Proforma.Estado.AUTORIZADA
                p.autorizada_por, p.fecha_autorizacion = request.user, timezone.now()
            else:
                p.estado = Proforma.Estado.POR_AUTORIZAR
                p.autorizada_por, p.fecha_autorizacion = None, None
            registrado = p.registrar_cliente() if form.hay_que_registrar_cliente else None
            p.save()
            lineas.instance = p
            lineas.save()
            p.titulo = p.resumen_desde_lineas()
            p.save(update_fields=["titulo"])
        if registrado:
            messages.success(request, f"«{registrado}» quedó registrado como cliente.")
        if autorizar:
            messages.success(request, f"Proforma {p.numero} guardada y autorizada (${p.total:,.2f}).")
            return redirect("trabajos:proformas")
        elif request.rol == MANAGER:
            messages.success(request, f"Proforma {p.numero} guardada; queda por autorizar (${p.total:,.2f}).")
        else:
            messages.success(request, f"Proforma {p.numero} enviada al Manager para su autorización (${p.total:,.2f}).")
        return redirect(p)
    titulo = f"Editar {proforma.numero}" if proforma else "Nueva proforma"
    return render(request, "trabajos/proforma_form.html", {
        "form": form, "lineas": lineas, "titulo": titulo, "proforma": proforma,
        "campos_datos": ["cliente", "fecha", "validez_dias", "porcentaje_iva"],
        "forma_pago_form": FormaPagoForm(),
    })


@requiere_rol(*GESTION)
def proforma_nueva(request):
    return _guardar_proforma(request)


@requiere_rol(*GESTION)
def proforma_editar(request, pk):
    proforma = get_object_or_404(Proforma, pk=pk)
    if not proforma.editable:
        messages.error(request, "Una proforma autorizada ya no se puede editar. Si hay que cambiarla, el Manager debe desautorizarla o devolverla para corregir.")
        return redirect(proforma)
    return _guardar_proforma(request, proforma)


@requiere_rol(*GESTION)
def proforma(request, pk):
    p = get_object_or_404(Proforma.objects.select_related("cliente"), pk=pk)
    return render(request, "trabajos/proforma.html", {"p": p, "lineas": p.lineas.all(), "orden": getattr(p, "orden", None)})


@requiere_rol(*GESTION)
@require_POST
def proforma_estado(request, pk):
    """Autorizar, desautorizar, devolver y procesar (Manager); enviar, generar la orden de trabajo y rechazada por el cliente."""
    p = get_object_or_404(Proforma, pk=pk)
    accion = request.POST.get("accion")
    observacion = request.POST.get("observacion", "").strip()
    E = Proforma.Estado
    transiciones = {
        "autorizar": ({E.POR_AUTORIZAR, E.DEVUELTA}, E.AUTORIZADA),
        "devolver": ({E.POR_AUTORIZAR, E.AUTORIZADA, E.ENVIADA}, E.DEVUELTA),
        "desautorizar": ({E.AUTORIZADA, E.ENVIADA}, E.POR_AUTORIZAR),
        "enviar": ({E.AUTORIZADA}, E.ENVIADA),
        "procesar": ({E.ENVIADA}, E.PROCESADA),
        "generar_orden": ({E.PROCESADA}, E.APROBADA),
        "rechazar": ({E.AUTORIZADA, E.ENVIADA, E.PROCESADA}, E.RECHAZADA),
        "reabrir": ({E.RECHAZADA}, E.POR_AUTORIZAR),
    }
    if accion in ("autorizar", "desautorizar", "devolver", "procesar") and request.rol != MANAGER:
        messages.error(request, "Solo el Manager puede autorizar, desautorizar, devolver o procesar proformas.")
        return redirect(p)
    if accion == "generar_orden" and getattr(p, "orden", None):
        messages.info(request, f"Esta proforma ya tiene la orden {p.orden.numero}.")
        return redirect(p.orden)
    if accion == "generar_orden" and p.estado == E.PROCESADA and not p.cliente:
        messages.error(request, f"«{p.cliente_nombre}» no está registrado. Regístralo como cliente para generar la orden de trabajo.")
        return redirect(p)
    if accion not in transiciones or p.estado not in transiciones[accion][0]:
        messages.error(request, "Esa acción no es posible en el estado actual de la proforma.")
        return redirect(p)
    if accion == "devolver" and not observacion:
        messages.error(request, "Escribe qué hay que corregir para devolver la proforma.")
        return redirect(p)
    with transaction.atomic():
        p.estado = transiciones[accion][1]
        campos = ["estado", "actualizado"]
        if accion in ("autorizar", "devolver", "desautorizar"):
            p.autorizada_por = request.user if accion == "autorizar" else None
            p.fecha_autorizacion = timezone.now() if accion == "autorizar" else None
            p.observacion_autorizacion = observacion
            campos += ["autorizada_por", "fecha_autorizacion", "observacion_autorizacion"]
        if accion == "procesar":
            p.procesada_por, p.fecha_procesada = request.user, timezone.now()
            campos += ["procesada_por", "fecha_procesada"]
        if accion in ("procesar", "rechazar"):
            p.fecha_respuesta = timezone.localdate()
            campos.append("fecha_respuesta")
        p.save(update_fields=campos)
        if accion == "generar_orden":
            orden = OrdenTrabajo.desde_proforma(p, request.user)
            messages.success(request, f"Se generó la orden {orden.numero} a partir de {p.numero}. Completa fechas, técnicos y herramientas.")
            return redirect("trabajos:orden_editar", pk=orden.pk)
    textos = {
        "autorizar": f"Proforma {p.numero} autorizada: ya se puede enviar al cliente.",
        "devolver": f"Proforma {p.numero} devuelta para corregir.",
        "desautorizar": f"Proforma {p.numero} desautorizada: ya se puede editar. Al guardar quedará por autorizar.",
        "enviar": f"Proforma {p.numero} marcada como enviada al cliente.",
        "procesar": f"Proforma {p.numero} procesada: ya se puede generar la orden de trabajo.",
        "rechazar": f"Proforma {p.numero} marcada como rechazada por el cliente.",
        "reabrir": f"Proforma {p.numero} reabierta: vuelve a autorización.",
    }
    messages.success(request, textos[accion])
    if accion == "desautorizar":
        return redirect("trabajos:proforma_editar", pk=p.pk)
    if accion == "autorizar":
        return redirect("trabajos:proformas")
    if accion == "devolver":
        siguiente = Proforma.objects.filter(estado=E.POR_AUTORIZAR).order_by("creado").first()
        if siguiente:  # el Manager sigue con la próxima pendiente
            return redirect(siguiente)
        return redirect("trabajos:proformas")
    return redirect(p)


@requiere_rol(*GESTION)
@require_POST
def proforma_registrar_cliente(request, pk):
    """Registra como cliente el nombre escrito en la proforma (no cambia nada de lo autorizado)."""
    p = get_object_or_404(Proforma, pk=pk)
    if p.cliente:
        messages.info(request, f"«{p.cliente}» ya está registrado.")
        return redirect(p)
    with transaction.atomic():
        cliente = p.registrar_cliente()
        p.save(update_fields=["cliente", "cliente_nombre", "actualizado"])
    messages.success(request, f"«{cliente}» quedó registrado como cliente. Completa sus datos cuando los tengas.")
    if request.POST.get("seguir") == "orden" and p.lista_para_orden:  # desde la ventana de Nueva orden
        return redirect(f"{reverse('trabajos:orden_nueva')}?proforma={p.pk}")
    return redirect(p)


# ---------------------------------------------------------------- formas de pago (catálogo)


@requiere_rol(*GESTION)
def formas_pago(request):
    form = FormaPagoForm(request.POST or None, initial={"orden": (FormaPago.objects.order_by("-orden").values_list("orden", flat=True).first() or 0) + 10})
    if form.is_valid():
        fp = form.save()
        messages.success(request, f"Forma de pago «{fp.nombre}» agregada.")
        return redirect("trabajos:formas_pago")
    return render(request, "trabajos/formas_pago.html", {"form": form, "formas": FormaPago.objects.all()})


@requiere_rol(*GESTION)
def forma_pago_editar(request, pk):
    fp = get_object_or_404(FormaPago, pk=pk)
    form = FormaPagoForm(request.POST or None, instance=fp)
    if form.is_valid():
        form.save()
        messages.success(request, "Forma de pago actualizada.")
        return redirect("trabajos:formas_pago")
    return render(request, "trabajos/formas_pago.html", {"form": form, "formas": FormaPago.objects.all(), "editando": fp})


@requiere_rol(*GESTION)
@require_POST
def forma_pago_activar(request, pk):
    fp = get_object_or_404(FormaPago, pk=pk)
    fp.activa = not fp.activa
    fp.save(update_fields=["activa"])
    messages.success(request, f"«{fp.nombre}» {'activada' if fp.activa else 'desactivada: ya no se ofrece en proformas nuevas'}.")
    return redirect("trabajos:formas_pago")


@requiere_rol(*GESTION)
@require_POST
def forma_pago_rapida(request):
    """Alta desde el formulario de proforma (diálogo): responde JSON."""
    from django.http import JsonResponse

    form = FormaPagoForm({"nombre": request.POST.get("nombre", ""), "activa": True,
                          "orden": (FormaPago.objects.order_by("-orden").values_list("orden", flat=True).first() or 0) + 10})
    if not form.is_valid():
        return JsonResponse({"errores": [e for lista in form.errors.values() for e in lista]}, status=400)
    fp = form.save()
    return JsonResponse({"nombre": fp.nombre})


# ---------------------------------------------------------------- productos (catálogo para las proformas)

def _filtro_tipo_producto(request):
    tipo = request.GET.get("tipo", "")
    return tipo if tipo in Producto.Tipo.values else ""


def _lista_productos(tipo):
    url = reverse("trabajos:productos")
    return f"{url}?tipo={tipo}" if tipo in Producto.Tipo.values else url


@requiere_rol(*GESTION)
def productos(request, pk=None):
    """Lista con filtro por tipo y formulario para agregar o editar (el que se edita va en la URL)."""
    editando = get_object_or_404(Producto, pk=pk) if pk else None
    tipo = _filtro_tipo_producto(request)
    inicial = {"tipo": tipo} if tipo and not editando else None
    form = ProductoForm(request.POST or None, instance=editando, initial=inicial)
    volver = _lista_productos(tipo)
    if form.is_valid():
        p = form.save()
        messages.success(request, f"Producto «{p.nombre}» {'actualizado' if editando else 'agregado'}.")
        return redirect(volver)
    todos = Producto.objects.all()
    conteos = {t: todos.filter(tipo=t).count() for t in Producto.Tipo.values}
    pestanas = [("", "Todos", todos.count())] + [(t, "Mano de obra" if t == Producto.Tipo.SERVICIO else "Material", conteos[t])
                                                 for t in Producto.Tipo.values]
    return render(request, "trabajos/productos.html", {
        "form": form, "editando": editando, "tipo": tipo, "pestanas": pestanas,
        "productos": todos.filter(tipo=tipo) if tipo else todos,
    })


@requiere_rol(*GESTION)
@require_POST
def producto_activar(request, pk):
    p = get_object_or_404(Producto, pk=pk)
    p.activo = not p.activo
    p.save(update_fields=["activo"])
    messages.success(request, f"«{p.nombre}» {'activado' if p.activo else 'desactivado: ya no se ofrece en las proformas'}.")
    return redirect(_lista_productos(request.POST.get("tipo")))


@requiere_rol(*GESTION)
@require_POST
def producto_eliminar(request, pk):
    """Borra el producto del catálogo. Las proformas guardan su propia copia, así que no cambian."""
    p = get_object_or_404(Producto, pk=pk)
    p.delete()
    messages.success(request, f"Producto «{p.nombre}» eliminado.")
    return redirect(_lista_productos(request.POST.get("tipo")))


@requiere_rol(*GESTION)
def productos_para_proforma(request):
    """Contenido de la ventana «Agregar producto» (fragmento HTML): se pide cada vez que se abre, así salen
    también los productos agregados en otra pestaña."""
    return render(request, "trabajos/_productos_para_proforma.html", {"productos": Producto.objects.filter(activo=True)})


# ---------------------------------------------------------------- herramientas (catálogo para las órdenes)

@requiere_rol(*GESTION)
def herramientas(request):
    form = HerramientaForm(request.POST or None)
    if form.is_valid():
        h = form.save()
        messages.success(request, f"Herramienta «{h.nombre}» agregada.")
        return redirect("trabajos:herramientas")
    return render(request, "trabajos/herramientas.html", {"form": form, "herramientas": Herramienta.objects.all()})


@requiere_rol(*GESTION)
def herramienta_editar(request, pk):
    h = get_object_or_404(Herramienta, pk=pk)
    form = HerramientaForm(request.POST or None, instance=h)
    if form.is_valid():
        form.save()
        messages.success(request, "Herramienta actualizada.")
        return redirect("trabajos:herramientas")
    return render(request, "trabajos/herramientas.html", {"form": form, "herramientas": Herramienta.objects.all(), "editando": h})


@requiere_rol(*GESTION)
@require_POST
def herramienta_eliminar(request, pk):
    """Borra la herramienta del catálogo. Las órdenes guardan su propia copia del texto, así que no cambian."""
    h = get_object_or_404(Herramienta, pk=pk)
    h.delete()
    messages.success(request, f"Herramienta «{h.nombre}» eliminada.")
    return redirect("trabajos:herramientas")


@requiere_rol(*GESTION)
@require_POST
def herramienta_activar(request, pk):
    h = get_object_or_404(Herramienta, pk=pk)
    h.activa = not h.activa
    h.save(update_fields=["activa"])
    messages.success(request, f"«{h.nombre}» {'activada' if h.activa else 'desactivada: ya no se ofrece en las órdenes'}.")
    return redirect("trabajos:herramientas")


# ---------------------------------------------------------------- órdenes de trabajo


@login_required
def ordenes(request):
    """Gestión: todas. Técnico: solo las órdenes en las que está asignado."""
    estado = request.GET.get("estado", "abiertas")
    q = request.GET.get("q", "").strip()
    base = OrdenTrabajo.objects.select_related("cliente").annotate(
        n_tecnicos=Count("tecnicos", distinct=True), n_informes=Count("informes", distinct=True),
    )
    if not _gestiona(request):
        base = base.filter(tecnicos=request.user)
    abiertas = [OrdenTrabajo.Estado.PENDIENTE, OrdenTrabajo.Estado.EN_CURSO]
    conteos = {
        "abiertas": base.filter(estado__in=abiertas).count(),
        "sin_tecnico": base.filter(estado__in=abiertas, n_tecnicos=0).count(),
        **{c: base.filter(estado=c).count() for c, _ in OrdenTrabajo.Estado.choices},
    }
    qs = base
    if estado == "abiertas":
        qs = qs.filter(estado__in=abiertas)
    elif estado == "sin_tecnico":
        qs = qs.filter(estado__in=abiertas, n_tecnicos=0)
    elif estado in OrdenTrabajo.Estado.values:
        qs = qs.filter(estado=estado)
    if q:
        qs = qs.filter(Q(numero__icontains=q) | Q(titulo__icontains=q) | Q(cliente__nombre__icontains=q))
    qs = qs.order_by("fecha_fin", "-creado") if estado in ("abiertas", "sin_tecnico") else qs.order_by("-creado")
    pestanas = [("abiertas", "Abiertas"), ("sin_tecnico", "Sin técnico")] if _gestiona(request) else [("abiertas", "Abiertas")]
    pestanas += [(c, n) for c, n in OrdenTrabajo.Estado.choices]
    pagina = Paginator(qs.prefetch_related("tecnicos"), 50).get_page(request.GET.get("page"))
    return render(request, "trabajos/ordenes.html", {
        "pagina": pagina, "estado": estado, "q": q, "conteos": conteos,
        "pestanas": [(c, n, conteos.get(c, 0)) for c, n in pestanas], "gestiona": _gestiona(request),
    })


def _proformas_listas():
    return Proforma.objects.filter(estado=Proforma.Estado.PROCESADA, orden__isnull=True).select_related("cliente").order_by("fecha_procesada")


ORDEN_LISTAS = {
    "": ("Más antiguas", ["fecha_procesada", "pk"]),
    "-procesada": ("Más recientes", ["-fecha_procesada", "-pk"]),
    "-numero": ("Número descendente", ["-numero"]),
    "cliente": ("Cliente (A-Z)", [Coalesce("cliente__nombre", "cliente_nombre"), "-numero"]),
}


def _fecha(texto):
    try:
        return parse_date(texto or "")
    except ValueError:
        return None


@requiere_rol(*GESTION)
def proformas_para_orden(request):
    """Contenido de la ventana «Seleccionar proforma» de Nueva orden (fragmento HTML, con filtros y páginas)."""
    qs = _proformas_listas()
    hay = qs.exists()
    q = request.GET.get("q", "").replace("\x00", "").strip()
    if q:
        qs = qs.filter(Q(numero__icontains=q) | Q(titulo__icontains=q) | Q(cliente__nombre__icontains=q)
                       | Q(cliente_nombre__icontains=q) | Q(lineas__descripcion__icontains=q)).distinct()
    cliente = request.GET.get("cliente", "")
    if cliente.isdecimal():
        qs = qs.filter(cliente=int(cliente))
    desde, hasta = _fecha(request.GET.get("desde")), _fecha(request.GET.get("hasta"))
    if desde:
        qs = qs.filter(fecha__gte=desde)
    if hasta:
        qs = qs.filter(fecha__lte=hasta)
    orden = request.GET.get("orden", "")
    # El orden va sobre una subconsulta: PostgreSQL no admite DISTINCT con expresiones de orden ajenas a las columnas.
    qs = Proforma.objects.filter(pk__in=qs.order_by().values("pk")).order_by(*ORDEN_LISTAS.get(orden, ORDEN_LISTAS[""])[1])
    pagina = Paginator(qs.select_related("cliente").prefetch_related("lineas"), 15).get_page(request.GET.get("page"))
    return render(request, "trabajos/_proformas_para_orden.html", {"pagina": pagina, "hay": hay})


def _guardar_orden(request, orden=None, proforma=None):
    inicial = (proforma.datos_para_orden() if proforma else _cliente_inicial(request)) if not orden else None
    form = OrdenForm(request.POST or None, instance=orden, initial=inicial, proforma=proforma)
    materiales = proforma.materiales_para_orden() if proforma and request.method != "POST" else []
    recursos = RecursosFormSet(request.POST or None, instance=form.instance, prefix="recursos", initial=materiales or None)
    if materiales:
        recursos.extra = len(materiales)
    if request.method == "POST" and form.is_valid() and recursos.is_valid():
        with transaction.atomic():
            libre = True
            if proforma:  # bloqueada: dos personas no pueden generar a la vez la orden de la misma proforma
                proforma = Proforma.objects.select_for_update().get(pk=proforma.pk)
                libre = proforma.lista_para_orden
            if libre:
                o = form.save(commit=False)
                if not o.pk:
                    o.creado_por = request.user
                if proforma:
                    o.proforma = proforma
                o.save()
                form.save_m2m()
                recursos.instance = o
                recursos.save()
                # Herramientas escritas a mano que se pidió guardar en el catálogo (cuadro al guardar la orden)
                pedidas = {Herramienta._clave(t) for t in request.POST.getlist("guardar_herramienta")}
                nuevas = Herramienta.guardar_nuevas([
                    (d["descripcion"], d.get("unidad")) for d in recursos.cleaned_data
                    if d and not d.get("DELETE") and d.get("tipo") == Recurso.Tipo.HERRAMIENTA
                    and Herramienta._clave(d.get("descripcion")) in pedidas
                ])
                if proforma:
                    proforma.estado = Proforma.Estado.APROBADA
                    proforma.save(update_fields=["estado", "actualizado"])
        if libre:
            messages.success(request, f"Orden {o.numero} guardada" + (f" a partir de {proforma.numero}." if proforma else "."))
            if nuevas:
                nombres = ", ".join(f"«{h.nombre}»" for h in nuevas)
                messages.success(request, f"Se guard{'aron' if len(nuevas) > 1 else 'ó'} en Herramientas: {nombres}.")
            return redirect(o)
        form.add_error(None, f"La proforma {proforma.numero} ya no está disponible: otra persona generó su orden o cambió su estado.")
    contexto = {
        "form": form, "recursos": recursos, "orden": orden, "proforma": proforma,
        "herramientas": Herramienta.objects.filter(activa=True),
        "herramientas_conocidas": sorted(Herramienta.conocidas()),
        "titulo": f"Editar {orden.numero}" if orden else "Nueva orden de trabajo",
    }
    if not orden:
        listas = _proformas_listas()
        contexto.update({
            "n_listas": listas.count(),
            "clientes_listas": Cliente.objects.filter(pk__in=listas.order_by().values("cliente")).order_by("nombre"),
            "cliente_filtro": request.GET.get("cliente", ""),
            "opciones_orden": [(k, t) for k, (t, _) in ORDEN_LISTAS.items()],
        })
    return render(request, "trabajos/orden_form.html", contexto)


@requiere_rol(*GESTION)
def orden_nueva(request):
    """Sin proforma, o cargada de una (?proforma=<id>): al guardar, la orden queda enlazada a ella."""
    elegida = (request.POST if request.method == "POST" else request.GET).get("proforma", "")
    if not elegida:
        return _guardar_orden(request)
    proforma = Proforma.objects.filter(pk=int(elegida)).first() if elegida.isdecimal() and len(elegida) < 19 else None
    if proforma is None:
        raise Http404
    if hasattr(proforma, "orden"):
        messages.info(request, f"La proforma {proforma.numero} ya tiene la orden {proforma.orden.numero}.")
        return redirect(proforma.orden)
    if not proforma.lista_para_orden:
        messages.error(request, f"La proforma {proforma.numero} aún no está procesada: no se puede cargar en una orden.")
        return redirect(proforma)
    if not proforma.cliente:
        messages.error(request, f"«{proforma.cliente_nombre}» no está registrado. Regístralo como cliente para crear la orden.")
        return redirect(proforma)
    return _guardar_orden(request, proforma=proforma)


@requiere_rol(*GESTION)
def orden_editar(request, pk):
    return _guardar_orden(request, get_object_or_404(OrdenTrabajo, pk=pk))


@login_required
def orden(request, pk):
    o = get_object_or_404(OrdenTrabajo.objects.select_related("cliente", "proforma"), pk=pk)
    gestiona = _gestiona(request)
    asignado = o.tecnicos.filter(pk=request.user.pk).exists()
    if not gestiona and not asignado:
        raise Http404
    if gestiona:
        from apps.gastos.models import costos_de

        gastos = o.gastos.select_related("proveedor")
        contexto_gastos = {"gastos": gastos, "gastos_totales": gastos.totales(), "costos": costos_de(o)}
    else:
        contexto_gastos = {}
    return render(request, "trabajos/orden.html", {
        **contexto_gastos,
        "o": o, "gestiona": gestiona, "asignado": asignado,
        "materiales": o.recursos.filter(tipo=Recurso.Tipo.MATERIAL),
        "herramientas": o.recursos.filter(tipo=Recurso.Tipo.HERRAMIENTA),
        "tecnicos_asignados": o.tecnicos.order_by("first_name", "username"),
        "informes": o.informes.select_related("tecnico"),
        "facturas": o.facturas.con_saldos() if gestiona and request.rol == ADMINISTRADOR else None,
        "estados": OrdenTrabajo.Estado.choices,
    })


@requiere_rol(*GESTION)
@require_POST
def orden_estado(request, pk):
    o = get_object_or_404(OrdenTrabajo, pk=pk)
    nuevo = request.POST.get("estado")
    if nuevo not in OrdenTrabajo.Estado.values:
        messages.error(request, "Estado no válido.")
        return redirect(o)
    o.estado = nuevo
    o.save(update_fields=["estado", "actualizado"])
    messages.success(request, f"Orden {o.numero}: {o.get_estado_display().lower()}.")
    return redirect(o)


# ---------------------------------------------------------------- informes (técnico)


@login_required
def informes(request):
    """«Generar informe»: el técnico reporta lo hecho en una de sus órdenes. Debajo, sus informes anteriores."""
    form = InformeForm(request.POST or None, tecnico=request.user, initial={"orden": request.GET.get("orden")})
    if form.is_valid():
        with transaction.atomic():
            inf = form.save(commit=False)
            inf.tecnico = request.user
            inf.creado_por = request.user
            inf.save()
            orden = inf.orden
            nuevo = OrdenTrabajo.Estado.TERMINADA if inf.trabajo_terminado else OrdenTrabajo.Estado.EN_CURSO
            if orden.estado != nuevo and orden.estado != OrdenTrabajo.Estado.TERMINADA:
                orden.estado = nuevo
                orden.save(update_fields=["estado", "actualizado"])
        texto = f"Informe de {orden.numero} guardado."
        if inf.trabajo_terminado:
            texto += " La orden quedó como terminada."
        messages.success(request, texto)
        return redirect("trabajos:informes")
    mios = Informe.objects.filter(tecnico=request.user).select_related("orden", "orden__cliente")[:30]
    return render(request, "trabajos/informes.html", {
        "form": form, "mios": mios, "hay_ordenes": form.fields["orden"].queryset.exists(),
    })


# ---------------------------------------------------------------- técnicos (Manager)


@requiere_rol(MANAGER)
def tecnicos_lista(request):
    abiertas = [OrdenTrabajo.Estado.PENDIENTE, OrdenTrabajo.Estado.EN_CURSO]
    inicio_mes = timezone.localdate().replace(day=1)
    lista = (
        tecnicos_y_desactivados()
        .select_related("perfil_tecnico")
        .annotate(
            abiertas=Count("ordenes_asignadas", filter=Q(ordenes_asignadas__estado__in=abiertas), distinct=True),
            terminadas=Count("ordenes_asignadas", filter=Q(ordenes_asignadas__estado=OrdenTrabajo.Estado.TERMINADA), distinct=True),
            informes_mes=Count("informes", filter=Q(informes__fecha__gte=inicio_mes), distinct=True),
        )
    )
    from apps.clientes.views import conteos_directorio

    return render(request, "trabajos/tecnicos.html", {"tecnicos": lista, **conteos_directorio()})


def tecnicos_y_desactivados():
    """Cuentas con rol Técnico de la empresa activa (habilitadas o no)."""
    from apps.configuracion.actual import empresa_actual
    from apps.usuarios.models import cuentas_de

    return cuentas_de(empresa_actual()).filter(groups__name=ROLES[TECNICO]).distinct().order_by("-is_active", "first_name", "username")


def _solo_tecnico(usuario):
    """El Manager solo puede editar cuentas que sean únicamente de técnico (no administradores ni managers)."""
    from apps.usuarios.roles import roles_de

    return not usuario.is_superuser and roles_de(usuario) == [TECNICO]


@requiere_rol(MANAGER)
def tecnico_nuevo(request):
    from apps.usuarios.forms import TecnicoForm
    from apps.usuarios.roles import asignar_roles

    form = TecnicoForm(request.POST or None, actor=request.user)
    if form.is_valid():
        u = form.save(commit=False)
        u.set_password(form.cleaned_data["password1"])
        u.save()
        asignar_roles(u, [TECNICO])
        form.guardar_perfil(u)
        messages.success(request, f"Técnico «{u.username}» creado. Ya puede iniciar sesión.")
        return redirect("trabajos:tecnicos")
    from apps.usuarios.forms import GRADOS_SUGERIDOS

    return render(request, "trabajos/tecnico_form.html", {"form": form, "titulo": "Nuevo técnico", "grados": GRADOS_SUGERIDOS})


@requiere_rol(MANAGER)
def tecnico_editar(request, pk):
    from django.contrib.auth import update_session_auth_hash

    from apps.usuarios.forms import GRADOS_SUGERIDOS, TecnicoForm

    usuario = get_object_or_404(tecnicos_y_desactivados(), pk=pk)
    if not _solo_tecnico(usuario):
        messages.error(request, "Esa cuenta tiene otros roles: se administra desde Usuarios.")
        return redirect("trabajos:tecnicos")
    form = TecnicoForm(request.POST or None, instance=usuario, actor=request.user)
    if form.is_valid():
        u = form.save(commit=False)
        if "activo" in form.cleaned_data and u != request.user:
            u.is_active = form.cleaned_data["activo"]
        nueva = form.cleaned_data.get("password1")
        if nueva:
            u.set_password(nueva)
        u.save()
        form.guardar_perfil(u)
        if nueva and u == request.user:
            update_session_auth_hash(request, u)
        messages.success(request, f"Técnico «{u.username}» actualizado" + (" y contraseña cambiada." if nueva else "."))
        return redirect("trabajos:tecnicos")
    ordenes = usuario.ordenes_asignadas.select_related("cliente").order_by("-creado")[:20]
    return render(request, "trabajos/tecnico_form.html", {
        "form": form, "cuenta": usuario, "titulo": f"Técnico: {usuario.get_full_name() or usuario.username}", "ordenes": ordenes,
        "grados": GRADOS_SUGERIDOS,
    })


@requiere_rol(MANAGER)
@require_POST
def tecnico_habilitar(request, pk):
    """Habilita o deshabilita la cuenta del técnico (deshabilitada: no puede iniciar sesión)."""

    usuario = get_object_or_404(tecnicos_y_desactivados(), pk=pk)
    if not _solo_tecnico(usuario) or usuario == request.user:
        messages.error(request, "Esa cuenta no se puede habilitar o deshabilitar desde aquí.")
        return redirect("trabajos:tecnicos")
    usuario.is_active = not usuario.is_active
    usuario.save(update_fields=["is_active"])
    nombre = usuario.get_full_name() or usuario.username
    if usuario.is_active:
        messages.success(request, f"{nombre} quedó habilitado: ya puede iniciar sesión.")
    else:
        messages.success(request, f"{nombre} quedó deshabilitado: ya no puede iniciar sesión.")
    return redirect("trabajos:tecnicos")


@requiere_rol(*GESTION)
def proforma_pdf(request, pk):
    """Proforma en PDF tamaño carta (estructura tipo RIDE: emisor, cliente, detalle, totales, condiciones)."""
    from django.conf import settings
    from django.http import HttpResponse
    from django.template.loader import render_to_string
    from django.utils.text import slugify
    from weasyprint import HTML

    from apps.configuracion.models import datos_emisor, tema_proforma

    p = get_object_or_404(Proforma.objects.select_related("cliente", "creado_por"), pk=pk)
    # Mientras está por autorizar, solo el Manager la ve, marcada como vista previa.
    vista_previa = p.estado == Proforma.Estado.POR_AUTORIZAR and request.rol == MANAGER
    if not p.autorizada and not vista_previa:
        messages.error(request, "El PDF se puede generar cuando el Manager haya autorizado la proforma.")
        return redirect(p)
    empresa = datos_emisor(request.empresa)
    logo = empresa.get("logo_ruta")
    html = render_to_string("trabajos/proforma_pdf.html", {
        "p": p, "lineas": p.lineas.all(), "empresa": empresa, "tema": tema_proforma(request.empresa),
        "logo": f"file://{logo}" if logo else None, "vista_previa": vista_previa,
        "elaborado_por": (p.creado_por.get_full_name() or p.creado_por.username) if p.creado_por else "",
    })
    pdf = HTML(string=html, base_url=str(settings.BASE_DIR)).write_pdf()
    respuesta = HttpResponse(pdf, content_type="application/pdf")
    nombre = f"{'Vista previa' if vista_previa else 'Proforma'} {p.numero} - {slugify(p.nombre_cliente)[:40]}.pdf"
    disposicion = "inline" if vista_previa or request.GET.get("ver") else "attachment"
    respuesta["Content-Disposition"] = f'{disposicion}; filename="{nombre}"'
    return respuesta
