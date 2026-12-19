"""Interfaz web renderizada en servidor para Viajes Aventura."""
import hmac
import os
import secrets
from functools import wraps
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from flask import Flask, abort, flash, g, redirect, render_template, request, session, url_for

from repositorio.conexion import ConexionBaseDatosError
from servicios import GestionViajes


BASE = Path(__file__).resolve().parent
load_dotenv(BASE / ".env", interpolate=False)


def _secret_key():
    configurada = os.getenv("FLASK_SECRET_KEY")
    if configurada:
        if len(configurada) < 32:
            raise RuntimeError("FLASK_SECRET_KEY debe tener al menos 32 caracteres.")
        return configurada
    local_app_data = os.getenv("LOCALAPPDATA")
    carpeta_clave = (
        Path(local_app_data) if local_app_data
        else Path.home() / "AppData" / "Local"
    ) / "ViajesAventura"
    carpeta_clave.mkdir(parents=True, exist_ok=True)
    ruta = carpeta_clave / "web_secret.key"
    if ruta.exists():
        clave = ruta.read_text(encoding="utf-8").strip()
        if len(clave) < 32:
            raise RuntimeError("El archivo local de clave web no es válido.")
        return clave
    clave = secrets.token_urlsafe(48)
    ruta.write_text(clave, encoding="utf-8")
    return clave


app = Flask(__name__)
app.config.update(
    SECRET_KEY=_secret_key(),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE", "").lower() in ("1", "true", "yes"),
    PERMANENT_SESSION_LIFETIME=28800,
    MAX_CONTENT_LENGTH=1024 * 1024,
)
gestion = GestionViajes()


@app.before_request
def preparar_sesion_y_usuario():
    g.usuario = None
    session.setdefault("_csrf_token", secrets.token_urlsafe(32))
    usuario_id = session.get("usuario_id")
    if usuario_id is not None:
        g.usuario = gestion.usuario_actual(usuario_id)
        if g.usuario is None:
            session.clear()
    if request.method == "POST":
        token = request.form.get("_csrf_token", "")
        esperado = session.get("_csrf_token", "")
        if not esperado or not hmac.compare_digest(token, esperado):
            abort(400, description="La sesión del formulario venció. Recarga la página e intenta nuevamente.")


def rol_requerido(*roles):
    def decorar(vista):
        @wraps(vista)
        def protegida(*args, **kwargs):
            if g.usuario is None:
                flash("Inicia sesión para continuar.", "error")
                return redirect(url_for("ingresar"))
            if g.usuario["rol"] not in roles:
                abort(403)
            return vista(*args, **kwargs)
        return protegida
    return decorar


def _mostrar_error_formulario(error):
    flash(str(error), "error")


@app.get("/")
def inicio():
    return render_template("inicio.html", paquetes=gestion.paquetes(disponibles=True))


@app.get("/destinos")
def catalogo_destinos():
    return render_template("catalogo_destinos.html", destinos=gestion.destinos())


@app.get("/empleos")
def empleos():
    mensajes = gestion.mensajes_cliente(g.usuario) if (
        g.usuario and g.usuario["rol"] == "cliente"
    ) else []
    return render_template("empleos.html", mensajes=mensajes)


@app.post("/empleos/mensajes")
@rol_requerido("cliente")
def enviar_mensaje_empleos():
    try:
        gestion.enviar_mensaje_cliente(g.usuario, request.form.get("contenido", ""))
    except ValueError as error:
        _mostrar_error_formulario(error)
    else:
        flash("Mensaje enviado al administrador.", "success")
    return redirect(url_for("empleos"))


@app.get("/paquetes")
def catalogo_paquetes():
    return render_template("inicio.html", paquetes=gestion.paquetes(disponibles=True))


@app.route("/registro", methods=["GET", "POST"])
def registro():
    if g.usuario:
        return redirect(url_for("inicio"))
    if request.method == "POST":
        try:
            usuario = gestion.registrar(
                request.form.get("nombre", ""),
                request.form.get("correo", ""),
                request.form.get("usuario", ""),
                request.form.get("contrasena", ""),
            )
        except ValueError as error:
            _mostrar_error_formulario(error)
        except psycopg.IntegrityError:
            flash("Ese nombre de usuario o correo ya está registrado.", "error")
        else:
            session.clear()
            session["usuario_id"] = usuario["id"]
            session.permanent = True
            flash("Cuenta de cliente creada correctamente.", "success")
            return redirect(url_for("inicio"))
    return render_template("registro.html")


@app.route("/ingresar", methods=["GET", "POST"])
def ingresar():
    if g.usuario:
        return redirect(url_for("inicio"))
    if request.method == "POST":
        usuario = gestion.autenticar(
            request.form.get("usuario", ""),
            request.form.get("contrasena", ""),
        )
        if usuario is None:
            flash("Usuario o contraseña incorrectos.", "error")
        else:
            session.clear()
            session["usuario_id"] = usuario["id"]
            session.permanent = True
            flash("Sesión iniciada.", "success")
            return redirect(url_for("inicio"))
    return render_template("ingresar.html")


@app.post("/salir")
def salir():
    session.clear()
    flash("Sesión cerrada.", "success")
    return redirect(url_for("inicio"))


@app.get("/admin/destinos")
@rol_requerido("administrador")
def destinos_admin():
    return render_template(
        "destinos.html", destinos=gestion.destinos(g.usuario, incluir_inactivos=True), editar=None
    )


@app.post("/admin/destinos")
@rol_requerido("administrador")
def crear_destino():
    try:
        gestion.guardar_destino(
            g.usuario, None, request.form.get("nombre", ""), request.form.get("ciudad", ""),
            request.form.get("pais", ""), request.form.get("descripcion", ""),
        )
    except ValueError as error:
        _mostrar_error_formulario(error)
    else:
        flash("Destino creado.", "success")
    return redirect(url_for("destinos_admin"))


@app.route("/admin/destinos/<int:destino_id>/editar", methods=["GET", "POST"])
@rol_requerido("administrador")
def editar_destino(destino_id):
    if request.method == "POST":
        try:
            gestion.guardar_destino(
                g.usuario, destino_id, request.form.get("nombre", ""),
                request.form.get("ciudad", ""), request.form.get("pais", ""),
                request.form.get("descripcion", ""),
            )
        except ValueError as error:
            _mostrar_error_formulario(error)
        else:
            flash("Destino actualizado.", "success")
        return redirect(url_for("destinos_admin"))
    destino = next(
        (item for item in gestion.destinos(g.usuario, incluir_inactivos=True)
         if item["id"] == destino_id),
        None,
    )
    if destino is None:
        abort(404)
    return render_template(
        "destinos.html",
        destinos=gestion.destinos(g.usuario, incluir_inactivos=True),
        editar=destino,
    )


@app.post("/admin/destinos/<int:destino_id>/estado")
@rol_requerido("administrador")
def cambiar_estado_destino(destino_id):
    try:
        gestion.cambiar_estado_destino(g.usuario, destino_id)
    except ValueError as error:
        _mostrar_error_formulario(error)
    else:
        flash("Estado del destino actualizado.", "success")
    return redirect(url_for("destinos_admin"))


@app.get("/admin/paquetes")
@rol_requerido("administrador")
def paquetes_admin():
    return render_template(
        "paquetes.html",
        paquetes=gestion.paquetes(usuario=g.usuario, incluir_inactivos=True),
        destinos=gestion.destinos(g.usuario, incluir_inactivos=True),
        editar=None,
    )


@app.post("/admin/paquetes")
@rol_requerido("administrador")
def crear_paquete():
    try:
        gestion.guardar_paquete(
            g.usuario, None, request.form.get("nombre", ""),
            request.form.get("descripcion", ""), request.form.get("fecha_inicio", ""),
            request.form.get("fecha_fin", ""), request.form.get("costo", ""),
            request.form.get("cupos", ""), request.form.getlist("destino_ids"),
        )
    except ValueError as error:
        _mostrar_error_formulario(error)
    else:
        flash("Paquete creado.", "success")
    return redirect(url_for("paquetes_admin"))


@app.route("/admin/paquetes/<int:paquete_id>/editar", methods=["GET", "POST"])
@rol_requerido("administrador")
def editar_paquete(paquete_id):
    paquetes = gestion.paquetes(usuario=g.usuario, incluir_inactivos=True)
    if request.method == "POST":
        try:
            gestion.guardar_paquete(
                g.usuario, paquete_id, request.form.get("nombre", ""),
                request.form.get("descripcion", ""), request.form.get("fecha_inicio", ""),
                request.form.get("fecha_fin", ""), request.form.get("costo", ""),
                request.form.get("cupos", ""), request.form.getlist("destino_ids"),
            )
        except ValueError as error:
            _mostrar_error_formulario(error)
        else:
            flash("Paquete actualizado.", "success")
        return redirect(url_for("paquetes_admin"))
    paquete = next((item for item in paquetes if item["id"] == paquete_id), None)
    if paquete is None:
        abort(404)
    return render_template(
        "paquetes.html", paquetes=paquetes,
        destinos=gestion.destinos(g.usuario, incluir_inactivos=True),
        editar=paquete,
    )


@app.post("/admin/paquetes/<int:paquete_id>/estado")
@rol_requerido("administrador")
def cambiar_estado_paquete(paquete_id):
    try:
        gestion.cambiar_estado_paquete(g.usuario, paquete_id)
    except ValueError as error:
        _mostrar_error_formulario(error)
    else:
        flash("Estado del paquete actualizado.", "success")
    return redirect(url_for("paquetes_admin"))


@app.get("/operacion/paquetes")
@rol_requerido("empleado", "administrador")
def paquetes_operacion():
    return render_template(
        "operacion_paquetes.html",
        paquetes=gestion.paquetes(usuario=g.usuario, incluir_inactivos=g.usuario["rol"] == "administrador"),
    )


@app.post("/operacion/paquetes/<int:paquete_id>/cupos")
@rol_requerido("empleado", "administrador")
def actualizar_cupos(paquete_id):
    try:
        gestion.actualizar_cupos_paquete(
            g.usuario, paquete_id, request.form.get("cupos", "")
        )
    except ValueError as error:
        _mostrar_error_formulario(error)
    else:
        flash("Disponibilidad actualizada.", "success")
    return redirect(url_for("paquetes_operacion"))


@app.post("/reservar/<int:paquete_id>")
@rol_requerido("cliente")
def reservar(paquete_id):
    try:
        reserva_id = gestion.reservar(
            g.usuario, paquete_id, request.form.get("cantidad", "")
        )
    except ValueError as error:
        _mostrar_error_formulario(error)
    else:
        flash(f"Solicitud de reserva #{reserva_id} enviada al operador.", "success")
    return redirect(url_for("inicio"))


@app.get("/reservas")
@rol_requerido("cliente", "empleado", "administrador")
def reservas():
    return render_template(
        "reservas.html",
        reservas=gestion.reservas(g.usuario),
        operador=g.usuario["rol"] in ("empleado", "administrador"),
    )


@app.post("/reservas/<int:reserva_id>/cancelar")
@rol_requerido("cliente")
def cancelar_reserva(reserva_id):
    try:
        gestion.cancelar_reserva_cliente(g.usuario, reserva_id)
    except ValueError as error:
        _mostrar_error_formulario(error)
    else:
        flash("Reserva cancelada. Los cupos volvieron a estar disponibles.", "success")
    return redirect(url_for("reservas"))


@app.get("/operacion/reservas")
@rol_requerido("empleado", "administrador")
def reservas_operacion():
    return render_template("reservas_operacion.html", reservas=gestion.reservas(g.usuario))


@app.post("/operacion/reservas/<int:reserva_id>")
@rol_requerido("empleado", "administrador")
def gestionar_reserva(reserva_id):
    try:
        gestion.gestionar_reserva_empleado(
            g.usuario, reserva_id, request.form.get("estado", ""),
            request.form.get("fecha_inicio", ""), request.form.get("fecha_fin", ""),
        )
    except ValueError as error:
        _mostrar_error_formulario(error)
    else:
        flash("Reserva actualizada.", "success")
    return redirect(url_for("reservas_operacion"))


@app.get("/admin/cuentas")
@rol_requerido("administrador")
def cuentas_admin():
    rol_inicial = request.args.get("rol", "cliente")
    if rol_inicial not in GestionViajes.ROLES:
        rol_inicial = "cliente"
    return render_template(
        "cuentas.html", usuarios=gestion.usuarios(g.usuario), rol_inicial=rol_inicial
    )


@app.post("/admin/cuentas")
@rol_requerido("administrador")
def crear_cuenta_admin():
    try:
        gestion.crear_usuario_admin(
            g.usuario, request.form.get("nombre", ""), request.form.get("correo", ""),
            request.form.get("usuario", ""), request.form.get("contrasena", ""),
            request.form.get("rol", ""),
        )
    except (ValueError, psycopg.IntegrityError) as error:
        _mostrar_error_formulario(
            "El usuario o correo ya existe." if isinstance(error, psycopg.IntegrityError) else error
        )
    else:
        flash("Cuenta creada.", "success")
    rol = request.form.get("rol", "cliente")
    if rol not in GestionViajes.ROLES:
        rol = "cliente"
    return redirect(url_for("cuentas_admin", rol=rol))


@app.post("/admin/cuentas/<int:usuario_id>")
@rol_requerido("administrador")
def actualizar_cuenta(usuario_id):
    try:
        activo_form = request.form.get("activo", "")
        if activo_form not in ("true", "false"):
            raise ValueError("El estado de cuenta no es válido.")
        gestion.actualizar_usuario(
            g.usuario, usuario_id, request.form.get("rol", ""),
            activo_form == "true",
        )
    except ValueError as error:
        _mostrar_error_formulario(error)
    else:
        flash("Cuenta actualizada.", "success")
    return redirect(url_for("cuentas_admin"))


@app.get("/admin/auditoria")
@rol_requerido("administrador")
def auditoria():
    return render_template("auditoria.html", eventos=gestion.auditoria(g.usuario))


@app.get("/admin/mensajes")
@rol_requerido("administrador")
def mensajes_admin():
    return render_template(
        "mensajes_admin.html", conversaciones=gestion.conversaciones_admin(g.usuario)
    )


@app.route("/admin/mensajes/<int:cliente_id>", methods=["GET", "POST"])
@rol_requerido("administrador")
def responder_mensajes_admin(cliente_id):
    if request.method == "POST":
        try:
            gestion.responder_mensaje_admin(
                g.usuario, cliente_id, request.form.get("contenido", "")
            )
        except ValueError as error:
            _mostrar_error_formulario(error)
        else:
            flash("Respuesta enviada al cliente.", "success")
        return redirect(url_for("responder_mensajes_admin", cliente_id=cliente_id))
    try:
        mensajes = gestion.conversacion_admin(g.usuario, cliente_id)
    except ValueError:
        abort(404)
    usuario = next(
        (item for item in gestion.usuarios(g.usuario) if item["id"] == cliente_id),
        None,
    )
    if usuario is None or usuario["rol"] != "cliente":
        abort(404)
    return render_template(
        "conversacion_admin.html", mensajes=mensajes, cliente=usuario
    )


@app.errorhandler(PermissionError)
def permiso_denegado(_error):
    return render_template("error.html", mensaje="No tienes permiso para esta operación."), 403


@app.errorhandler(psycopg.IntegrityError)
def error_integridad(error):
    app.logger.info("Operación de base de datos rechazada (%s).", type(error).__name__)
    return render_template(
        "error.html", mensaje="No se pudo guardar: revisa los datos y las relaciones existentes."
    ), 409


@app.errorhandler(psycopg.Error)
def error_base_datos(error):
    app.logger.error("Error de base de datos (%s).", type(error).__name__)
    return render_template(
        "error.html", mensaje="No se pudo completar la operación. Verifica la conexión a la base de datos."
    ), 503


@app.errorhandler(ConexionBaseDatosError)
def error_conexion(_error):
    app.logger.error("No se pudo conectar con PostgreSQL.")
    return render_template(
        "error.html", mensaje="No se pudo conectar con la base de datos. Verifica la configuración."
    ), 503


@app.errorhandler(403)
def prohibido(_error):
    return render_template("error.html", mensaje="No tienes permiso para acceder a esta sección."), 403


@app.errorhandler(404)
def no_encontrado(_error):
    return render_template("error.html", mensaje="No se encontró la página solicitada."), 404


@app.errorhandler(400)
def solicitud_invalida(error):
    mensaje = getattr(error, "description", "La solicitud no es válida.")
    return render_template("error.html", mensaje=mensaje), 400
