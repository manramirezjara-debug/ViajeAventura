"""Reglas de negocio y autorización para Viajes Aventura."""
import base64
import hashlib
import hmac
import re
import secrets
from datetime import date
from decimal import Decimal, InvalidOperation

from cuentas import cuenta_desde_fila
from repositorio.conexion import obtener_conexion
from repositorio.viajes_repo import ViajesRepositorio


def generate_password_hash(contrasena, method="pbkdf2:sha256:600000"):
    """Genera un hash compatible con el formato de Werkzeug, sin depender de Flask/Werkzeug."""
    if not isinstance(contrasena, str):
        raise TypeError("La contraseña debe ser texto.")
    partes = method.split(":")
    if len(partes) != 3 or partes[0] != "pbkdf2":
        raise ValueError("Método de contraseña no compatible.")
    _, hash_name, iteraciones_texto = partes
    iteraciones = int(iteraciones_texto)
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(hash_name, contrasena.encode("utf-8"), salt, iteraciones)
    salt_texto = base64.b64encode(salt).decode("ascii").rstrip("=")
    digest_texto = base64.b64encode(digest).decode("ascii").rstrip("=")
    return f"{method}${salt_texto}${digest_texto}"


def check_password_hash(password_hash, contrasena):
    """Comprueba hashes PBKDF2 generados por Werkzeug, sin requerir el paquete Werkzeug."""
    if not isinstance(password_hash, str) or not isinstance(contrasena, str):
        return False
    try:
        method, salt_texto, digest_texto = password_hash.split("$", 2)
        partes = method.split(":")
        if len(partes) != 3 or partes[0] != "pbkdf2":
            return False
        _, hash_name, iteraciones_texto = partes
        iteraciones = int(iteraciones_texto)

        def decodificar(texto):
            return base64.b64decode(texto + "=" * (-len(texto) % 4), validate=True)

        try:
            salt = decodificar(salt_texto)
        except (ValueError, base64.binascii.Error):
            salt = salt_texto.encode("utf-8")
        try:
            esperado = decodificar(digest_texto)
        except (ValueError, base64.binascii.Error):
            esperado = bytes.fromhex(digest_texto)

        calculado = hashlib.pbkdf2_hmac(
            hash_name, contrasena.encode("utf-8"), salt, iteraciones, dklen=len(esperado)
        )
        return hmac.compare_digest(calculado, esperado)
    except (ValueError, TypeError, OverflowError, KeyError):
        return False


class GestionViajes:
    ROLES = {"administrador", "empleado", "cliente"}

    def _exigir_rol(self, usuario, *roles):
        if not usuario or usuario.get("rol") not in roles or not usuario.get("activo", True):
            raise PermissionError("Tu cuenta no tiene permiso para esta operación.")

    def _validar_texto(self, valor, etiqueta, maximo=500):
        if not isinstance(valor, str) or not valor.strip() or len(valor.strip()) > maximo:
            raise ValueError(f"{etiqueta} es obligatorio y no debe superar {maximo} caracteres.")
        return valor.strip()

    def _fecha(self, valor, etiqueta):
        try:
            resultado = valor if isinstance(valor, date) else date.fromisoformat(valor)
        except (TypeError, ValueError) as error:
            raise ValueError(f"{etiqueta} debe ser una fecha válida.") from error
        return resultado

    def _dinero(self, valor):
        try:
            importe = Decimal(str(valor).replace(",", "."))
        except (InvalidOperation, ValueError) as error:
            raise ValueError("El costo debe ser un número válido.") from error
        if (not importe.is_finite() or importe <= 0
                or importe > Decimal("9999999999.99")
                or importe != importe.quantize(Decimal("0.01"))):
            raise ValueError("El costo debe ser positivo y tener hasta dos decimales.")
        return importe

    def _entero_positivo(self, valor, etiqueta, maximo=2147483647):
        try:
            numero = int(valor)
        except (TypeError, ValueError) as error:
            raise ValueError(f"{etiqueta} debe ser un entero positivo.") from error
        if (isinstance(valor, bool) or str(numero) != str(valor).strip()
                or numero <= 0 or numero > maximo):
            raise ValueError(f"{etiqueta} debe ser un entero positivo.")
        return numero

    def registro_inicial_requerido(self):
        with obtener_conexion() as conexion:
            return not ViajesRepositorio(conexion).hay_administrador()

    def _validar_datos_cuenta(self, nombre, correo, usuario, contrasena):
        nombre = self._validar_texto(nombre, "El nombre", 120)
        correo = self._validar_texto(correo, "El correo", 254).lower()
        usuario = self._validar_texto(usuario, "El usuario", 40)
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", correo):
            raise ValueError("Ingresa un correo electrónico válido.")
        if len(usuario) < 3 or not re.fullmatch(r"[\w.-]+", usuario, flags=re.UNICODE):
            raise ValueError("El usuario debe tener al menos 3 caracteres y usar letras, números, punto o guion.")
        if not isinstance(contrasena, str) or len(contrasena) < 8 or len(contrasena) > 1024:
            raise ValueError("La contraseña debe tener entre 8 y 1024 caracteres.")
        return nombre, correo, usuario, generate_password_hash(
            contrasena, method="pbkdf2:sha256:600000"
        )

    def registrar(self, nombre, correo, usuario, contrasena):
        nombre, correo, usuario, clave = self._validar_datos_cuenta(
            nombre, correo, usuario, contrasena
        )
        with obtener_conexion() as conexion:
            fila = ViajesRepositorio(conexion).crear_usuario(
                nombre, correo, usuario, clave, "cliente"
            )
        return cuenta_desde_fila(fila)

    def crear_administrador_inicial(self, nombre, correo, usuario, contrasena):
        nombre, correo, usuario, clave = self._validar_datos_cuenta(
            nombre, correo, usuario, contrasena
        )
        with obtener_conexion() as conexion:
            repo = ViajesRepositorio(conexion)
            repo.bloquear_registro_inicial()
            if repo.hay_administrador():
                raise ValueError("Ya existe un administrador. No se creó otra cuenta.")
            fila = repo.crear_usuario(nombre, correo, usuario, clave, "administrador")
        return cuenta_desde_fila(fila)

    def autenticar(self, usuario, contrasena):
        if not isinstance(usuario, str) or not isinstance(contrasena, str):
            return None
        with obtener_conexion() as conexion:
            fila = ViajesRepositorio(conexion).usuario_por_nombre(usuario.strip())
        if fila is None or not fila["activo"]:
            return None
        try:
            valido = check_password_hash(fila["contrasena_hash"], contrasena)
        except (ValueError, TypeError):
            return None
        if not valido:
            return None
        fila.pop("contrasena_hash", None)
        return cuenta_desde_fila(fila)

    def usuario_actual(self, usuario_id):
        with obtener_conexion() as conexion:
            fila = ViajesRepositorio(conexion).usuario_por_id(usuario_id)
        return cuenta_desde_fila(fila) if fila and fila["activo"] else None

    def destinos(self, usuario=None, incluir_inactivos=False):
        if incluir_inactivos:
            self._exigir_rol(usuario, "administrador")
        with obtener_conexion() as conexion:
            return ViajesRepositorio(conexion).destinos(incluir_inactivos)

    def guardar_destino(self, usuario, destino_id, nombre, ciudad, pais, descripcion):
        self._exigir_rol(usuario, "administrador")
        if destino_id is not None:
            destino_id = self._entero_positivo(destino_id, "El destino", 9223372036854775807)
        datos = (
            self._validar_texto(nombre, "El nombre", 120),
            self._validar_texto(ciudad, "La ciudad", 120),
            self._validar_texto(pais, "El país", 120),
            self._validar_texto(descripcion, "La descripción", 2000),
        )
        with obtener_conexion() as conexion:
            repo = ViajesRepositorio(conexion)
            if destino_id is None:
                destino = repo.crear_destino(*datos)
                repo.registrar_auditoria(
                    usuario["id"], "crear_destino", "destino", destino["id"]
                )
                return destino
            destino = repo.actualizar_destino(destino_id, *datos)
            if destino is None:
                raise ValueError("El destino no existe.")
            repo.registrar_auditoria(
                usuario["id"], "actualizar_destino", "destino", destino_id
            )
            return destino

    def cambiar_estado_destino(self, usuario, destino_id):
        self._exigir_rol(usuario, "administrador")
        destino_id = self._entero_positivo(destino_id, "El destino", 9223372036854775807)
        with obtener_conexion() as conexion:
            repo = ViajesRepositorio(conexion)
            destino = repo.destino(destino_id)
            if destino is None:
                raise ValueError("El destino no existe.")
            if not repo.cambiar_estado_destino(destino_id, not destino["activo"], usuario["id"]):
                raise ValueError("No se pudo actualizar el destino.")

    def paquetes(self, disponibles=False, usuario=None, incluir_inactivos=False):
        if incluir_inactivos:
            self._exigir_rol(usuario, "administrador")
        with obtener_conexion() as conexion:
            return ViajesRepositorio(conexion).paquetes(
                disponibles, incluir_inactivos=incluir_inactivos
            )

    def guardar_paquete(self, usuario, paquete_id, nombre, descripcion, inicio, fin,
                        costo, cupos, destino_ids):
        self._exigir_rol(usuario, "administrador")
        if paquete_id is not None:
            paquete_id = self._entero_positivo(
                paquete_id, "El paquete", 9223372036854775807
            )
        nombre = self._validar_texto(nombre, "El nombre", 160)
        descripcion = self._validar_texto(descripcion, "La descripción", 3000)
        inicio = self._fecha(inicio, "La fecha de inicio")
        fin = self._fecha(fin, "La fecha de término")
        if fin < inicio:
            raise ValueError("La fecha de término no puede ser anterior a la fecha de inicio.")
        costo = self._dinero(costo)
        cupos = self._entero_positivo(cupos, "La cantidad de cupos")
        try:
            ids = sorted({
                self._entero_positivo(value, "El destino", 9223372036854775807)
                for value in destino_ids
            })
        except TypeError as error:
            raise ValueError("Selecciona al menos un destino.") from error
        if not ids:
            raise ValueError("Selecciona al menos un destino.")
        with obtener_conexion() as conexion:
            repo = ViajesRepositorio(conexion)
            destinos_activos = {destino["id"] for destino in repo.destinos()}
            if not set(ids).issubset(destinos_activos):
                raise ValueError("Solo se pueden asociar destinos activos. Reactiva el destino primero.")
            if paquete_id is None:
                return repo.crear_paquete(
                    nombre, descripcion, inicio, fin, costo, cupos, ids, usuario["id"]
                )
            paquete = repo.actualizar_paquete(
                paquete_id, nombre, descripcion, inicio, fin, costo, cupos, ids, usuario["id"]
            )
            if paquete is None:
                raise ValueError("El paquete no existe o el nuevo cupo es menor que las reservas existentes.")
            return paquete

    def cambiar_estado_paquete(self, usuario, paquete_id):
        self._exigir_rol(usuario, "administrador")
        paquete_id = self._entero_positivo(paquete_id, "El paquete", 9223372036854775807)
        with obtener_conexion() as conexion:
            repo = ViajesRepositorio(conexion)
            paquete = repo.paquete(paquete_id)
            if paquete is None:
                raise ValueError("El paquete no existe.")
            if not repo.cambiar_estado_paquete(paquete_id, not paquete["activo"], usuario["id"]):
                raise ValueError("No se pudo actualizar el paquete.")

    def actualizar_cupos_paquete(self, usuario, paquete_id, cupos):
        self._exigir_rol(usuario, "empleado", "administrador")
        paquete_id = self._entero_positivo(paquete_id, "El paquete", 9223372036854775807)
        cupos = self._entero_positivo(cupos, "La cantidad de cupos")
        with obtener_conexion() as conexion:
            repo = ViajesRepositorio(conexion)
            paquete = repo.paquete(paquete_id)
            if paquete is None:
                raise ValueError("El paquete no existe.")
            if usuario["rol"] == "empleado" and (
                not paquete["activo"]
                or any(not destino["activo"] for destino in paquete["destinos"])
            ):
                raise ValueError("Solo puedes cambiar cupos de paquetes activos.")
            repo.actualizar_cupos_paquete(paquete_id, cupos, usuario["id"])

    def crear_usuario_admin(self, actor, nombre, correo, usuario, contrasena, rol):
        self._exigir_rol(actor, "administrador")
        if rol not in ("cliente", "empleado", "administrador"):
            raise ValueError("Selecciona un rol válido.")
        nombre, correo, usuario, clave = self._validar_datos_cuenta(
            nombre, correo, usuario, contrasena
        )
        with obtener_conexion() as conexion:
            fila = ViajesRepositorio(conexion).crear_usuario(
                nombre, correo, usuario, clave, rol, actor["id"]
            )
        return cuenta_desde_fila(fila)

    def usuarios(self, actor):
        self._exigir_rol(actor, "administrador")
        with obtener_conexion() as conexion:
            filas = ViajesRepositorio(conexion).usuarios()
        return [cuenta_desde_fila(fila) for fila in filas]

    def actualizar_usuario(self, actor, usuario_id, rol, activo):
        self._exigir_rol(actor, "administrador")
        usuario_id = self._entero_positivo(usuario_id, "La cuenta", 9223372036854775807)
        if rol not in self.ROLES or not isinstance(activo, bool):
            raise ValueError("Rol o estado de cuenta no válido.")
        with obtener_conexion() as conexion:
            ViajesRepositorio(conexion).actualizar_usuario(
                actor["id"], usuario_id, rol, activo
            )

    def reservar(self, usuario, paquete_id, cantidad):
        self._exigir_rol(usuario, "cliente")
        paquete_id = self._entero_positivo(paquete_id, "El paquete", 9223372036854775807)
        cantidad = self._entero_positivo(cantidad, "La cantidad de personas")
        with obtener_conexion() as conexion:
            reserva_id = ViajesRepositorio(conexion).crear_reserva(
                usuario["id"], paquete_id, cantidad
            )
            if reserva_id is None:
                raise ValueError("No hay cupos suficientes o el paquete ya no está disponible.")
            return reserva_id

    def cancelar_reserva_cliente(self, usuario, reserva_id):
        self._exigir_rol(usuario, "cliente")
        reserva_id = self._entero_positivo(reserva_id, "La reserva", 9223372036854775807)
        with obtener_conexion() as conexion:
            ViajesRepositorio(conexion).cancelar_reserva_cliente(usuario["id"], reserva_id)

    def gestionar_reserva_empleado(self, usuario, reserva_id, estado, inicio, fin):
        self._exigir_rol(usuario, "empleado", "administrador")
        reserva_id = self._entero_positivo(reserva_id, "La reserva", 9223372036854775807)
        inicio = self._fecha(inicio, "La fecha de inicio") if inicio else None
        fin = self._fecha(fin, "La fecha de término") if fin else None
        if inicio and fin and fin < inicio:
            raise ValueError("La fecha de término no puede ser anterior a la fecha de inicio.")
        if (inicio and inicio < date.today()) or (fin and fin < date.today()):
            raise ValueError("Las fechas de la reserva no pueden estar en el pasado.")
        with obtener_conexion() as conexion:
            ViajesRepositorio(conexion).gestionar_reserva_empleado(
                usuario["id"], reserva_id, estado, inicio, fin
            )

    def reservas(self, usuario):
        self._exigir_rol(usuario, "cliente", "empleado", "administrador")
        with obtener_conexion() as conexion:
            repo = ViajesRepositorio(conexion)
            if usuario["rol"] == "cliente":
                reservas = repo.reservas(usuario["id"])
            else:
                reservas = repo.reservas()
        for reserva in reservas:
            reserva["puede_cancelar"] = (
                reserva["estado"] != "cancelada" and reserva["fecha_inicio"] > date.today()
            )
        return reservas

    def auditoria(self, usuario):
        self._exigir_rol(usuario, "administrador")
        with obtener_conexion() as conexion:
            return ViajesRepositorio(conexion).auditoria()

    def mensajes_cliente(self, usuario):
        self._exigir_rol(usuario, "cliente")
        with obtener_conexion() as conexion:
            return ViajesRepositorio(conexion).mensajes_cliente(usuario["id"])

    def enviar_mensaje_cliente(self, usuario, contenido):
        self._exigir_rol(usuario, "cliente")
        contenido = self._validar_texto(contenido, "El mensaje", 2000)
        with obtener_conexion() as conexion:
            mensaje_id = ViajesRepositorio(conexion).enviar_mensaje_cliente(
                usuario["id"], contenido
            )
            if mensaje_id is None:
                raise ValueError("No hay un administrador activo disponible en este momento.")
            return mensaje_id

    def conversaciones_admin(self, usuario):
        self._exigir_rol(usuario, "administrador")
        with obtener_conexion() as conexion:
            return ViajesRepositorio(conexion).conversaciones_admin(usuario["id"])

    def conversacion_admin(self, usuario, cliente_id):
        self._exigir_rol(usuario, "administrador")
        cliente_id = self._entero_positivo(
            cliente_id, "La cuenta de cliente", 9223372036854775807
        )
        with obtener_conexion() as conexion:
            repo = ViajesRepositorio(conexion)
            cliente = repo.usuario_por_id(cliente_id)
            if cliente is None or cliente["rol"] != "cliente":
                raise ValueError("No se encontró la cuenta de cliente.")
            return repo.conversacion_admin(cliente_id)

    def responder_mensaje_admin(self, usuario, cliente_id, contenido):
        self._exigir_rol(usuario, "administrador")
        cliente_id = self._entero_positivo(
            cliente_id, "La cuenta de cliente", 9223372036854775807
        )
        contenido = self._validar_texto(contenido, "El mensaje", 2000)
        with obtener_conexion() as conexion:
            return ViajesRepositorio(conexion).enviar_respuesta_admin(
                usuario["id"], cliente_id, contenido
            )
