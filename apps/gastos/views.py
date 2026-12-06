from urllib.parse import urlencode

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST

from apps.facturas.templatetags.novera import dinero
from apps.trabajos.models import OrdenTrabajo
from apps.usuarios.permisos import requiere_rol
from apps.usuarios.roles import ADMINISTRADOR, MANAGER

from .forms import GastoForm, ProveedorForm
from .models import UMBRAL_ALERTA, Costos, Gasto, Proveedor, en_alerta, ordenes_con_costos

GESTION = (ADMINISTRADOR, MANAGER)
ABIERTAS = [OrdenTrabajo.Estado.PENDIENTE, OrdenTrabajo.Estado.EN_CURSO]
TIPOS = [("", "Todos"), ("ordenes", "De órdenes de trabajo"), ("generales", "Gastos generales")]


def _fecha(texto):
    try:
        return parse_date(texto or "")
    except ValueError:
        return None


def _id(texto):
    return int(texto) if (texto or "").isdecimal() and len(texto) < 19 else None


# ---------------------------------------------------------------- gastos


@requiere_rol(*GESTION)
def lista(request):
    g = request.GET
    q = g.get("q", "").replace("\x00", "").strip()
    tipo = g.get("tipo", "") if g.get("tipo") in dict(TIPOS) else ""
    categoria = g.get("categoria", "") if g.get("categoria") in Gasto.Categoria.values else ""
    desde, hasta = _fecha(g.get("desde")), _fecha(g.get("hasta"))
    orden = OrdenTrabajo.objects.filter(pk=_id(g.get("orden"))).first() if _id(g.get("orden")) else None
    proveedor = Proveedor.objects.filter(pk=_id(g.get("proveedor"))).first() if _id(g.get("proveedor")) else None

    qs = Gasto.objects.all()
    if q:
        qs = qs.filter(Q(descripcion__icontains=q) | Q(numero_comprobante__icontains=q) | Q(proveedor__nombre__icontains=q)
                       | Q(orden__numero__icontains=q) | Q(orden__titulo__icontains=q) | Q(orden__cliente__nombre__icontains=q))
    if categoria:
        qs = qs.filter(categoria=categoria)
    if desde:
        qs = qs.filter(fecha__gte=desde)
    if hasta:
        qs = qs.filter(fecha__lte=hasta)
    if orden:
        qs = qs.filter(orden=orden)
    if proveedor:
        qs = qs.filter(proveedor=proveedor)
    conteos = {"": qs.count(), "ordenes": qs.filter(orden__isnull=False).count(), "generales": qs.filter(orden__isnull=True).count()}
    if tipo == "ordenes":
        qs = qs.filter(orden__isnull=False)
    elif tipo == "generales":
        qs = qs.filter(orden__isnull=True)

    hoy = timezone.localdate()
    del_mes = Gasto.objects.filter(fecha__gte=hoy.replace(day=1), fecha__lte=hoy)
    filtros = {"q": q, "tipo": tipo, "categoria": categoria, "desde": g.get("desde", "") if desde else "",
               "hasta": g.get("hasta", "") if hasta else "", "orden": orden.pk if orden else "",
               "proveedor": proveedor.pk if proveedor else ""}
    sin_tipo = urlencode({k: v for k, v in filtros.items() if v and k != "tipo"})
    pagina = Paginator(qs.select_related("orden__cliente", "proveedor"), 50).get_page(g.get("page"))
    return render(request, "gastos/lista.html", {
        "pagina": pagina, "totales": qs.totales(), "q": q, "tipo": tipo, "categoria": categoria,
        "desde": filtros["desde"], "hasta": filtros["hasta"], "orden": orden, "proveedor": proveedor,
        "pestanas": [(c, n, conteos[c]) for c, n in TIPOS], "sin_tipo": sin_tipo,
        "filtros": urlencode({k: v for k, v in filtros.items() if v}),
        "hay_filtros": any(v for k, v in filtros.items() if k != "tipo"),
        "categorias": Gasto.Categoria.choices,
        "mes": {"total": del_mes.totales()["total"], "ordenes": del_mes.filter(orden__isnull=False).totales()["total"],
                "generales": del_mes.filter(orden__isnull=True).totales()["total"]},
        "n_alerta": en_alerta(ordenes_con_costos(OrdenTrabajo.objects.filter(estado__in=ABIERTAS))).count(),
    })


def _guardar(request, gasto=None):
    inicial = {}
    if gasto is None:
        orden = _id(request.GET.get("orden"))
        if orden and OrdenTrabajo.objects.filter(pk=orden).exists():
            inicial["orden"] = orden
        if request.GET.get("general"):
            inicial["destino"] = "general"
        if _fecha(request.GET.get("fecha")):
            inicial["fecha"] = request.GET["fecha"]
    form = GastoForm(request.POST or None, instance=gasto, initial=inicial)
    if request.method == "POST" and form.is_valid():
        nuevo = form.instance.pk is None
        g = form.save(commit=False)
        if nuevo:
            g.creado_por = request.user
        g.save()
        destino = g.orden.numero if g.orden_id else "gastos generales"
        messages.success(request, f"Gasto de {dinero(g.total)} {'registrado' if nuevo else 'actualizado'} en {destino}.")
        if "otro" in request.POST:
            params = {"fecha": g.fecha.isoformat(), **({"orden": g.orden_id} if g.orden_id else {"general": 1})}
            return redirect(f"{reverse('gastos:nuevo')}?{urlencode(params)}")
        siguiente = request.POST.get("siguiente", "")
        if siguiente.startswith("/") and not siguiente.startswith("//"):
            return redirect(siguiente)
        return redirect(g.orden if g.orden_id else "gastos:lista")
    orden_id = form["orden"].value() if not form.is_bound or form.data.get("destino") != "general" else None
    orden = OrdenTrabajo.objects.select_related("proforma").filter(pk=_id(str(orden_id or ""))).first()
    costos = ordenes_con_costos(OrdenTrabajo.objects.filter(pk=orden.pk)).first() if orden else None
    if costos:
        costos.resumen = Costos(costos.valor_cotizado, costos.gasto_neto)
    return render(request, "gastos/form.html", {
        "form": form, "gasto": gasto, "orden_actual": orden, "costos": costos,
        "siguiente": request.GET.get("siguiente", request.POST.get("siguiente", "")),
        "titulo": "Editar gasto" if gasto else "Registrar gasto",
    })


@requiere_rol(*GESTION)
def nuevo(request):
    return _guardar(request)


@requiere_rol(*GESTION)
def editar(request, pk):
    return _guardar(request, get_object_or_404(Gasto, pk=pk))


@requiere_rol(*GESTION)
@require_POST
def eliminar(request, pk):
    g = get_object_or_404(Gasto, pk=pk)
    orden = g.orden
    g.delete()
    messages.success(request, f"Gasto «{g.descripcion}» eliminado.")
    return redirect(orden if orden else "gastos:lista")


# ---------------------------------------------------------------- costo por orden


@requiere_rol(*GESTION)
def costos(request):
    """Cada orden de trabajo con su valor cotizado, lo gastado y el margen; alerta si el gasto pasa del 70 %."""
    filtro = request.GET.get("filtro", "con_gastos")
    q = request.GET.get("q", "").replace("\x00", "").strip()
    base = ordenes_con_costos(OrdenTrabajo.objects.select_related("cliente"))
    if q:
        base = base.filter(Q(numero__icontains=q) | Q(titulo__icontains=q) | Q(cliente__nombre__icontains=q))
    opciones = {
        "con_gastos": ("Con gastos", base.filter(n_gastos__gt=0)),
        "alerta": (f"Sobre el {int(UMBRAL_ALERTA * 100)} %", en_alerta(base)),
        "abiertas": ("Abiertas", base.filter(estado__in=ABIERTAS)),
        "todas": ("Todas", base),
    }
    if filtro not in opciones:
        filtro = "con_gastos"
    qs = opciones[filtro][1].order_by("-creado")
    pagina = Paginator(qs, 50).get_page(request.GET.get("page"))
    for o in pagina:
        o.costos = Costos(o.valor_cotizado, o.gasto_neto)
    return render(request, "gastos/costos.html", {
        "pagina": pagina, "filtro": filtro, "q": q,
        "pestanas": [(c, nombre, qs_.count()) for c, (nombre, qs_) in opciones.items()],
        "filtros": urlencode({k: v for k, v in {"filtro": filtro, "q": q}.items() if v}),
        "umbral": int(UMBRAL_ALERTA * 100),
    })


# ---------------------------------------------------------------- proveedores


def _proveedores():
    return Proveedor.objects.annotate(n_gastos=Count("gastos"), total_gastos=Sum("gastos__subtotal")).order_by("-activo", "nombre")


@requiere_rol(*GESTION)
def proveedores(request):
    q = request.GET.get("q", "").replace("\x00", "").strip()
    form = ProveedorForm(request.POST or None, initial={"activo": True})
    if form.is_valid():
        p = form.save()
        messages.success(request, f"Proveedor «{p.nombre}» agregado.")
        return redirect("gastos:proveedores")
    lista_ = _proveedores()
    if q:
        lista_ = lista_.filter(Q(nombre__icontains=q) | Q(identificacion__icontains=q))
    pagina = Paginator(lista_, 50).get_page(request.GET.get("page"))
    return render(request, "gastos/proveedores.html", {"form": form, "pagina": pagina, "q": q,
                                                       "filtros": urlencode({"q": q}) if q else ""})


@requiere_rol(*GESTION)
def proveedor_editar(request, pk):
    p = get_object_or_404(Proveedor, pk=pk)
    form = ProveedorForm(request.POST or None, instance=p)
    if form.is_valid():
        form.save()
        messages.success(request, "Proveedor actualizado.")
        return redirect("gastos:proveedores")
    pagina = Paginator(_proveedores(), 50).get_page(request.GET.get("page"))
    return render(request, "gastos/proveedores.html", {"form": form, "pagina": pagina, "editando": p})


@requiere_rol(*GESTION)
@require_POST
def proveedor_activar(request, pk):
    p = get_object_or_404(Proveedor, pk=pk)
    p.activo = not p.activo
    p.save(update_fields=["activo"])
    messages.success(request, f"«{p.nombre}» {'activado' if p.activo else 'desactivado: ya no se ofrece en gastos nuevos'}.")
    return redirect("gastos:proveedores")


@requiere_rol(*GESTION)
@require_POST
def proveedor_rapido(request):
    """Alta desde el formulario de gasto (diálogo): responde JSON."""
    form = ProveedorForm({"nombre": request.POST.get("nombre", ""), "identificacion": request.POST.get("identificacion", ""),
                          "telefono": "", "activo": True, "notas": ""})
    if not form.is_valid():
        return JsonResponse({"errores": [e for lista_ in form.errors.values() for e in lista_]}, status=400)
    p = form.save()
    return JsonResponse({"id": p.pk, "nombre": p.nombre})
