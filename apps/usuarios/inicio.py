"""Pantalla de inicio: menú de mosaicos según el rol activo, e «Información general» del Manager."""

from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone

from apps.clientes.models import Cliente, Equipo
from apps.facturas.models import Estado, Factura
from apps.trabajos.models import Informe, OrdenTrabajo, Proforma

from .permisos import requiere_rol
from .roles import ADMINISTRADOR, MANAGER, ROLES, TECNICO

ABIERTAS = [OrdenTrabajo.Estado.PENDIENTE, OrdenTrabajo.Estado.EN_CURSO]


def _plural(n, palabra, sufijo="s"):
    if n != 1 and " " in palabra:  # «proforma lista» → «proformas listas»
        return f"{n} " + " ".join(p + sufijo for p in palabra.split())
    return f"{n} {palabra}{sufijo if n != 1 else ''}"


def _mosaico_gastos(hoy):
    """«Gestionar gastos» (Manager y Administrador): lo gastado en el mes y las órdenes abiertas en alerta."""
    from apps.facturas.templatetags.novera import dinero
    from apps.gastos.models import Gasto, en_alerta, ordenes_con_costos

    del_mes = Gasto.objects.filter(fecha__gte=hoy.replace(day=1), fecha__lte=hoy).totales()
    en_rojo = en_alerta(ordenes_con_costos(OrdenTrabajo.objects.filter(estado__in=ABIERTAS))).count()
    return {"icono": "gasto", "titulo": "Gestionar gastos", "url": reverse("gastos:lista"), "color": "naranja",
            "dato": f"{dinero(del_mes['total'])} este mes · órdenes y generales", "ancho": True, "medio": True,
            "alerta": f"{en_rojo} {'orden' if en_rojo == 1 else 'órdenes'} sobre el 70 %" if en_rojo else ""}


def _mosaicos(request):
    hoy = timezone.localdate()
    if request.rol == TECNICO:
        mias = OrdenTrabajo.objects.filter(tecnicos=request.user, estado__in=ABIERTAS)
        atrasadas = mias.filter(fecha_fin__lt=hoy).count()
        return [
            {"icono": "orden", "titulo": "Mis órdenes de trabajo", "url": reverse("trabajos:ordenes"), "color": "azul",
             "dato": _plural(mias.count(), "abierta"), "alerta": _plural(atrasadas, "atrasada") if atrasadas else ""},
            {"icono": "informe", "titulo": "Generar informe", "url": reverse("trabajos:informes"), "color": "naranja",
             "dato": "Lo realizado en una orden"},
        ]

    abiertas = OrdenTrabajo.objects.filter(estado__in=ABIERTAS)
    sin_tecnico = abiertas.filter(tecnicos__isnull=True).count()
    por_autorizar = Proforma.objects.filter(estado=Proforma.Estado.POR_AUTORIZAR).count()
    devueltas = Proforma.objects.filter(estado=Proforma.Estado.DEVUELTA).count()
    por_procesar = Proforma.objects.filter(estado=Proforma.Estado.ENVIADA).count()
    listas = Proforma.objects.filter(estado=Proforma.Estado.PROCESADA, orden__isnull=True).count()
    if request.rol == MANAGER:
        avisos = [f"{por_autorizar} por autorizar" if por_autorizar else "", f"{por_procesar} por procesar" if por_procesar else ""]
        alerta_pf = " · ".join(a for a in avisos if a)
        dato_pf = "Autorizar y procesar cotizaciones"
    else:
        alerta_pf = _plural(devueltas, "devuelta") if devueltas else ""
        dato_pf = "Cotizaciones: crear y enviar a autorizar"
    proformas = {"icono": "proforma", "titulo": "Administrar proformas", "url": reverse("trabajos:proformas"),
                 "color": "verde", "dato": dato_pf, "alerta": alerta_pf}
    avisos_ot = [_plural(listas, "proforma lista") if listas else "", f"{sin_tecnico} sin técnico" if sin_tecnico else ""]
    ordenes = {"icono": "orden", "titulo": "Administrar órdenes de trabajo",
               "url": reverse("trabajos:orden_nueva") if listas else reverse("trabajos:ordenes"),
               "color": "azul", "dato": _plural(abiertas.count(), "abierta"),
               "alerta": " · ".join(a for a in avisos_ot if a)}

    gastos = _mosaico_gastos(hoy)
    if request.rol == MANAGER:
        from apps.clientes.views import conteos_directorio

        conteos = conteos_directorio()
        n_clientes, n_tecnicos = conteos["n_clientes"], conteos["n_tecnicos"]
        return [
            {"icono": "cliente", "titulo": "Administrar clientes y técnicos", "url": reverse("clientes:lista"),
             "color": "verde", "dato": f"{_plural(n_clientes, 'cliente')} · {_plural(n_tecnicos, 'técnico')}"},
            {"icono": "equipo", "titulo": "Administrar equipos", "url": reverse("clientes:equipos"), "color": "amarillo",
             "dato": "Ascensores y equipos de cada cliente"},
            proformas,
            ordenes,
            gastos,
            {"icono": "panel", "titulo": "Revisar información general", "url": reverse("informacion"), "color": "violeta",
             "dato": "Órdenes, proformas y técnicos", "ancho": True, "medio": True},
        ]

    # Administrador
    vencidas = Factura.objects.con_saldos(hoy).filter(estado=Estado.VENCIDA).count()
    return [
        proformas,
        ordenes,
        {"icono": "factura", "titulo": "Generar factura o recibo", "url": reverse("facturas:nueva"), "color": "amarillo",
         "dato": "Registrar o importar de FactureroMovil"},
        {"icono": "finanzas", "titulo": "Cargar pagos", "url": reverse("finanzas"), "color": "naranja",
         "dato": "Cobros, abonos y retenciones",
         "alerta": f"{_plural(vencidas, 'factura')} vencida{'s' if vencidas != 1 else ''}" if vencidas else ""},
        gastos,
        {"icono": "panel", "titulo": "Revisar datos financieros", "url": reverse("dashboard"), "color": "violeta",
         "dato": "Facturación, cobros y cartera", "ancho": True, "medio": True},
    ]


@login_required
def inicio(request):
    mosaicos = _mosaicos(request)
    return render(request, "inicio.html", {
        "mosaicos": mosaicos, "rol_nombre_largo": ROLES.get(request.rol, ""),
        "columnas": 3 if sum(1 for m in mosaicos if not m.get("ancho")) == 6 else 4,
    })


@requiere_rol(ADMINISTRADOR)
def finanzas(request):
    """«Cargar pagos»: registrar cobros de facturas, en lote o desde el reporte de FactureroMovil."""
    hoy = timezone.localdate()
    abiertas = Factura.objects.por_cobrar(hoy)
    return render(request, "finanzas.html", {
        "n_por_cobrar": abiertas.count(),
        "n_vencidas": abiertas.filter(estado=Estado.VENCIDA).count(),
        "ultima_importada": Factura.objects.filter(importada=True).order_by("-creado").values_list("creado", flat=True).first(),
    })


@requiere_rol(ADMINISTRADOR, MANAGER)
def informacion_general(request):
    """Resumen operativo para el Manager: órdenes, proformas, técnicos, equipos e informes."""
    hoy = timezone.localdate()
    inicio_mes = hoy.replace(day=1)
    abiertas = OrdenTrabajo.objects.filter(estado__in=ABIERTAS)
    pf_mes = Proforma.objects.filter(fecha__gte=inicio_mes)
    pf_respondidas = Proforma.objects.filter(estado__in=[Proforma.Estado.APROBADA, Proforma.Estado.RECHAZADA])
    aprobadas = pf_respondidas.filter(estado=Proforma.Estado.APROBADA).count()
    from apps.trabajos.views import tecnicos_y_desactivados

    carga = (
        tecnicos_y_desactivados().filter(is_active=True)
        .annotate(
            abiertas=Count("ordenes_asignadas", filter=Q(ordenes_asignadas__estado__in=ABIERTAS), distinct=True),
            informes_mes=Count("informes", filter=Q(informes__fecha__gte=inicio_mes), distinct=True),
        )
    )
    return render(request, "informacion.html", {
        "hoy": hoy,
        "kpis": {
            "abiertas": abiertas.count(),
            "atrasadas": abiertas.filter(fecha_fin__lt=hoy).count(),
            "sin_tecnico": abiertas.filter(tecnicos__isnull=True).count(),
            "terminadas_mes": OrdenTrabajo.objects.filter(estado=OrdenTrabajo.Estado.TERMINADA, actualizado__date__gte=inicio_mes).count(),
            "pf_por_responder": Proforma.objects.filter(estado=Proforma.Estado.POR_AUTORIZAR).count(),
            "pf_mes": pf_mes.count(),
            "tasa_aprobacion": round(aprobadas / pf_respondidas.count() * 100) if pf_respondidas.exists() else None,
            "clientes": Cliente.objects.filter(activo=True).count(),
            "equipos": Equipo.objects.filter(activo=True).count(),
            "informes_mes": Informe.objects.filter(fecha__gte=inicio_mes).count(),
        },
        "atrasadas": abiertas.filter(fecha_fin__lt=hoy).select_related("cliente").order_by("fecha_fin")[:8],
        "proximas": abiertas.filter(fecha_fin__gte=hoy).select_related("cliente").order_by("fecha_fin")[:8],
        "carga": carga,
        "ultimos_informes": Informe.objects.select_related("orden", "tecnico").order_by("-fecha", "-creado")[:8],
    })
