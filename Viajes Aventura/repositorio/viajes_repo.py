from datetime import date

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb


class ViajesRepositorio:
    def __init__(self, conexion):
        self._conexion = conexion

    def _uno(self, sql, parametros=()):
        with self._conexion.cursor(row_factory=dict_row) as cursor:
            cursor.execute(sql, parametros)
            return cursor.fetchone()

    def _varios(self, sql, parametros=()):
        with self._conexion.cursor(row_factory=dict_row) as cursor:
            cursor.execute(sql, parametros)
            return cursor.fetchall()

    def bloquear_registro_inicial(self):
        with self._conexion.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s, %s)", (3021, 4))

    def hay_administrador(self):
        fila = self._uno(
            """
            SELECT EXISTS (
                SELECT 1 FROM viajes_aventura.usuario
                WHERE rol = %s AND activo
            ) AS existe
            """,
            ("administrador",),
        )
        return fila["existe"]

    def registrar_auditoria(self, actor_id, accion, entidad, entidad_id, detalle=None):
        self._uno(
            """
            INSERT INTO viajes_aventura.auditoria (actor_id, accion, entidad, entidad_id, detalle)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING id
            """,
            (actor_id, accion, entidad, entidad_id, Jsonb(detalle or {})),
        )

    def crear_usuario(self, nombre, correo, usuario, contrasena_hash,
                      rol="cliente", actor_id=None):
        fila = self._uno(
            """
            INSERT INTO viajes_aventura.usuario (nombre, correo, usuario, contrasena_hash, rol)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING id, nombre, correo, usuario, rol, activo
            """,
            (nombre, correo, usuario, contrasena_hash, rol),
        )
        self.registrar_auditoria(
            actor_id or fila["id"], "crear_cuenta", "usuario", fila["id"], {"rol": rol}
        )
        return fila

    def usuarios(self):
        return self._varios(
            """
            SELECT id, nombre, correo, usuario, rol, activo
            FROM viajes_aventura.usuario ORDER BY nombre, id
            """
        )

    def actualizar_usuario(self, actor_id, usuario_id, rol, activo):
        with self._conexion.cursor(row_factory=dict_row) as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s, %s)", (3021, 5))
            cursor.execute(
                "SELECT id, rol, activo FROM viajes_aventura.usuario WHERE id = %s FOR UPDATE",
                (usuario_id,),
            )
            actual = cursor.fetchone()
            if actual is None:
                raise ValueError("La cuenta no existe.")
            if usuario_id == actor_id and (rol != actual["rol"] or not activo):
                raise ValueError("No puedes cambiar tu propio rol ni desactivar tu cuenta.")
            if actual["rol"] == "administrador" and actual["activo"] and (
                rol != "administrador" or not activo
            ):
                cursor.execute(
                    """
                    SELECT COUNT(*) AS cantidad
                    FROM viajes_aventura.usuario
                    WHERE rol = 'administrador' AND activo AND id <> %s
                    """,
                    (usuario_id,),
                )
                if cursor.fetchone()["cantidad"] == 0:
                    raise ValueError("No puedes quitar o desactivar al último administrador activo.")
            cursor.execute(
                """
                UPDATE viajes_aventura.usuario SET rol = %s, activo = %s
                WHERE id = %s
                RETURNING id, rol, activo
                """,
                (rol, activo, usuario_id),
            )
            actualizado = cursor.fetchone()
            self.registrar_auditoria(
                actor_id, "actualizar_cuenta", "usuario", usuario_id,
                {"rol_anterior": actual["rol"], "rol_nuevo": rol,
                 "activo_anterior": actual["activo"], "activo_nuevo": activo},
            )
        return actualizado

    def usuario_por_nombre(self, usuario):
        return self._uno(
            """
            SELECT id, nombre, correo, usuario, contrasena_hash, rol, activo
            FROM viajes_aventura.usuario
            WHERE LOWER(usuario) = LOWER(%s)
            """,
            (usuario,),
        )

    def usuario_por_id(self, usuario_id):
        return self._uno(
            """
            SELECT id, nombre, correo, usuario, rol, activo
            FROM viajes_aventura.usuario WHERE id = %s
            """,
            (usuario_id,),
        )

    def destinos(self, incluir_inactivos=False):
        filtro = "" if incluir_inactivos else "WHERE activo"
        return self._varios(
            f"""
            SELECT id, nombre, ciudad, pais, descripcion, activo
            FROM viajes_aventura.destino {filtro} ORDER BY nombre, pais
            """
        )

    def destino(self, destino_id):
        return self._uno(
            """
            SELECT id, nombre, ciudad, pais, descripcion, activo
            FROM viajes_aventura.destino WHERE id = %s
            """,
            (destino_id,),
        )

    def crear_destino(self, nombre, ciudad, pais, descripcion):
        return self._uno(
            """
            INSERT INTO viajes_aventura.destino (nombre, ciudad, pais, descripcion)
            VALUES (%s, %s, %s, %s)
            RETURNING id, nombre, ciudad, pais, descripcion
            """,
            (nombre, ciudad, pais, descripcion),
        )

    def actualizar_destino(self, destino_id, nombre, ciudad, pais, descripcion):
        return self._uno(
            """
            UPDATE viajes_aventura.destino
            SET nombre = %s, ciudad = %s, pais = %s, descripcion = %s
            WHERE id = %s
            RETURNING id, nombre, ciudad, pais, descripcion
            """,
            (nombre, ciudad, pais, descripcion, destino_id),
        )

    def cambiar_estado_destino(self, destino_id, activo, actor_id):
        fila = self._uno(
            """
            UPDATE viajes_aventura.destino SET activo = %s
            WHERE id = %s RETURNING id
            """,
            (activo, destino_id),
        )
        if fila:
            self.registrar_auditoria(
                actor_id, "cambiar_estado", "destino", destino_id, {"activo": activo}
            )
        return fila

    def paquetes(self, disponibles=False, incluir_inactivos=False):
        condiciones = []
        if disponibles:
            condiciones.extend([
                "p.cupos_disponibles > 0",
                "p.fecha_inicio >= CURRENT_DATE",
            ])
        if not incluir_inactivos:
            condiciones.extend([
                "p.activo",
                """NOT EXISTS (
                    SELECT 1 FROM viajes_aventura.paquete_destino AS pdi
                    JOIN viajes_aventura.destino AS di ON di.id = pdi.destino_id
                    WHERE pdi.paquete_id = p.id AND NOT di.activo
                )""",
            ])
        filtro = "WHERE " + " AND ".join(condiciones) if condiciones else ""
        return self._varios(
            f"""
            SELECT p.id, p.nombre, p.descripcion, p.fecha_inicio, p.fecha_fin,
                   p.costo, p.cupos_totales, p.cupos_disponibles, p.activo,
                   COALESCE(
                       jsonb_agg(
                           jsonb_build_object(
                               'id', d.id, 'nombre', d.nombre,
                              'ciudad', d.ciudad, 'pais', d.pais, 'activo', d.activo
                           ) ORDER BY d.nombre
                       ) FILTER (WHERE d.id IS NOT NULL),
                       '[]'::jsonb
                   ) AS destinos
            FROM viajes_aventura.paquete AS p
            LEFT JOIN viajes_aventura.paquete_destino AS pd ON pd.paquete_id = p.id
            LEFT JOIN viajes_aventura.destino AS d ON d.id = pd.destino_id
            {filtro}
            GROUP BY p.id
            ORDER BY p.fecha_inicio, p.nombre
            """
        )

    def paquete(self, paquete_id):
        filas = self._varios(
            """
            SELECT p.id, p.nombre, p.descripcion, p.fecha_inicio, p.fecha_fin,
                   p.costo, p.cupos_totales, p.cupos_disponibles, p.activo,
                   COALESCE(
                       jsonb_agg(
                           jsonb_build_object(
                               'id', d.id, 'nombre', d.nombre,
                              'ciudad', d.ciudad, 'pais', d.pais, 'activo', d.activo
                           ) ORDER BY d.nombre
                       ) FILTER (WHERE d.id IS NOT NULL),
                       '[]'::jsonb
                   ) AS destinos
            FROM viajes_aventura.paquete AS p
            LEFT JOIN viajes_aventura.paquete_destino AS pd ON pd.paquete_id = p.id
            LEFT JOIN viajes_aventura.destino AS d ON d.id = pd.destino_id
            WHERE p.id = %s
            GROUP BY p.id
            """,
            (paquete_id,),
        )
        return filas[0] if filas else None

    def actualizar_paquete(self, paquete_id, nombre, descripcion, inicio, fin,
                           costo, cupos, destinos, actor_id):
        with self._conexion.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                """
                UPDATE viajes_aventura.paquete
                SET nombre = %s, descripcion = %s, fecha_inicio = %s, fecha_fin = %s,
                    costo = %s, cupos_disponibles = cupos_disponibles + %s - cupos_totales,
                    cupos_totales = %s
                WHERE id = %s AND cupos_disponibles + %s - cupos_totales >= 0
                RETURNING id
                """,
                (nombre, descripcion, inicio, fin, costo, cupos, cupos, paquete_id, cupos),
            )
            if cursor.fetchone() is None:
                return None
            cursor.execute(
                "DELETE FROM viajes_aventura.paquete_destino WHERE paquete_id = %s",
                (paquete_id,),
            )
            cursor.executemany(
                """
                INSERT INTO viajes_aventura.paquete_destino (paquete_id, destino_id)
                VALUES (%s, %s)
                """,
                [(paquete_id, destino_id) for destino_id in destinos],
            )
            self.registrar_auditoria(
                actor_id, "actualizar_paquete", "paquete", paquete_id,
                {"nombre": nombre, "cupos_totales": cupos},
            )
        return self.paquete(paquete_id)

    def crear_paquete(self, nombre, descripcion, inicio, fin, costo, cupos, destinos,
                      actor_id):
        with self._conexion.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                """
                INSERT INTO viajes_aventura.paquete
                    (nombre, descripcion, fecha_inicio, fecha_fin, costo,
                     cupos_totales, cupos_disponibles)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (nombre, descripcion, inicio, fin, costo, cupos, cupos),
            )
            paquete_id = cursor.fetchone()["id"]
            cursor.executemany(
                """
                INSERT INTO viajes_aventura.paquete_destino (paquete_id, destino_id)
                VALUES (%s, %s)
                """,
                [(paquete_id, destino_id) for destino_id in destinos],
            )
            self.registrar_auditoria(
                actor_id, "crear_paquete", "paquete", paquete_id,
                {"nombre": nombre, "cupos_totales": cupos},
            )
        return self.paquete(paquete_id)

    def cambiar_estado_paquete(self, paquete_id, activo, actor_id):
        fila = self._uno(
            """
            UPDATE viajes_aventura.paquete SET activo = %s
            WHERE id = %s RETURNING id
            """,
            (activo, paquete_id),
        )
        if fila:
            self.registrar_auditoria(
                actor_id, "cambiar_estado", "paquete", paquete_id, {"activo": activo}
            )
        return fila

    def actualizar_cupos_paquete(self, paquete_id, cupos, actor_id):
        with self._conexion.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                "SELECT id FROM viajes_aventura.paquete WHERE id = %s FOR UPDATE",
                (paquete_id,),
            )
            if cursor.fetchone() is None:
                raise ValueError("El paquete no existe.")
            cursor.execute(
                """
                SELECT p.cupos_totales,
                       COALESCE(SUM(r.cantidad_personas)
                           FILTER (WHERE r.estado IN ('pendiente', 'confirmada')), 0) AS ocupados
                FROM viajes_aventura.paquete AS p
                LEFT JOIN viajes_aventura.reserva AS r ON r.paquete_id = p.id
                WHERE p.id = %s
                GROUP BY p.id
                """,
                (paquete_id,),
            )
            paquete = cursor.fetchone()
            if paquete is None:
                raise ValueError("El paquete no existe.")
            if cupos < paquete["ocupados"]:
                raise ValueError("Los cupos no pueden ser menores que las reservas activas.")
            cursor.execute(
                """
                UPDATE viajes_aventura.paquete
                SET cupos_totales = %s, cupos_disponibles = %s - %s
                WHERE id = %s
                """,
                (cupos, cupos, paquete["ocupados"], paquete_id),
            )
            self.registrar_auditoria(
                actor_id, "actualizar_cupos", "paquete", paquete_id, {"cupos_totales": cupos}
            )

    def crear_reserva(self, usuario_id, paquete_id, cantidad):
        with self._conexion.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                """
                UPDATE viajes_aventura.paquete AS p
                SET cupos_disponibles = p.cupos_disponibles - %s
                WHERE p.id = %s AND p.activo AND p.cupos_disponibles >= %s
                  AND p.fecha_inicio >= CURRENT_DATE
                  AND NOT EXISTS (
                      SELECT 1
                      FROM viajes_aventura.paquete_destino AS pd
                      JOIN viajes_aventura.destino AS d ON d.id = pd.destino_id
                      WHERE pd.paquete_id = p.id AND NOT d.activo
                  )
                RETURNING costo, nombre, fecha_inicio, fecha_fin
                """,
                (cantidad, paquete_id, cantidad),
            )
            paquete = cursor.fetchone()
            if paquete is None:
                return None
            cursor.execute(
                """
                INSERT INTO viajes_aventura.reserva
                    (usuario_id, paquete_id, paquete_nombre, fecha_inicio, fecha_fin,
                     cantidad_personas, costo_total, estado)
                VALUES (%s, %s, %s, %s, %s, %s, %s, 'pendiente')
                RETURNING id
                """,
                (
                    usuario_id, paquete_id, paquete["nombre"], paquete["fecha_inicio"],
                    paquete["fecha_fin"], cantidad, paquete["costo"] * cantidad,
                ),
            )
            reserva_id = cursor.fetchone()["id"]
            self.registrar_auditoria(
                usuario_id, "crear_reserva", "reserva", reserva_id,
                {"paquete_id": paquete_id, "personas": cantidad},
            )
        return reserva_id

    def cancelar_reserva_cliente(self, usuario_id, reserva_id):
        with self._conexion.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                """
                SELECT paquete_id, cantidad_personas, estado, fecha_inicio
                FROM viajes_aventura.reserva
                WHERE id = %s AND usuario_id = %s
                FOR UPDATE
                """,
                (reserva_id, usuario_id),
            )
            reserva = cursor.fetchone()
            if reserva is None:
                raise ValueError("La reserva no existe.")
            if reserva["estado"] == "cancelada":
                raise ValueError("La reserva ya está cancelada.")
            if reserva["fecha_inicio"] <= date.today():
                raise ValueError("Solo puedes cancelar antes de la fecha de inicio del viaje.")
            cursor.execute(
                "UPDATE viajes_aventura.reserva SET estado = 'cancelada' WHERE id = %s",
                (reserva_id,),
            )
            cursor.execute(
                """
                UPDATE viajes_aventura.paquete
                SET cupos_disponibles = LEAST(cupos_totales, cupos_disponibles + %s)
                WHERE id = %s
                """,
                (reserva["cantidad_personas"], reserva["paquete_id"]),
            )
            self.registrar_auditoria(
                usuario_id, "cancelar_reserva", "reserva", reserva_id, {"origen": "cliente"}
            )

    def gestionar_reserva_empleado(self, actor_id, reserva_id, estado, inicio=None, fin=None):
        with self._conexion.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                """
                SELECT paquete_id, cantidad_personas, estado AS estado_anterior,
                       fecha_inicio, fecha_fin
                FROM viajes_aventura.reserva WHERE id = %s FOR UPDATE
                """,
                (reserva_id,),
            )
            reserva = cursor.fetchone()
            if reserva is None:
                raise ValueError("La reserva no existe.")
            if estado not in ("confirmada", "cancelada"):
                raise ValueError("Estado de reserva no válido.")
            if reserva["estado_anterior"] == "cancelada":
                raise ValueError("Una reserva cancelada no se puede reactivar.")
            inicio_final = inicio or reserva["fecha_inicio"]
            fin_final = fin or reserva["fecha_fin"]
            if fin_final < inicio_final:
                raise ValueError("La fecha de término no puede ser anterior a la fecha de inicio.")
            if estado == "cancelada" and reserva["estado_anterior"] != "cancelada":
                cursor.execute(
                    """
                    UPDATE viajes_aventura.paquete
                    SET cupos_disponibles = LEAST(cupos_totales, cupos_disponibles + %s)
                    WHERE id = %s
                    """,
                    (reserva["cantidad_personas"], reserva["paquete_id"]),
                )
            cursor.execute(
                """
                UPDATE viajes_aventura.reserva
                SET estado = %s, fecha_inicio = COALESCE(%s, fecha_inicio),
                    fecha_fin = COALESCE(%s, fecha_fin)
                WHERE id = %s
                """,
                (estado, inicio, fin, reserva_id),
            )
            self.registrar_auditoria(
                actor_id, "gestionar_reserva", "reserva", reserva_id,
                {"estado_anterior": reserva["estado_anterior"], "estado_nuevo": estado,
                 "fecha_inicio": inicio.isoformat() if inicio else None,
                 "fecha_fin": fin.isoformat() if fin else None},
            )

    def auditoria(self, limite=200):
        return self._varios(
            """
            SELECT a.id, a.actor_id, u.usuario AS actor, a.accion, a.entidad,
                   a.entidad_id, a.detalle, a.creada_en
            FROM viajes_aventura.auditoria AS a
            LEFT JOIN viajes_aventura.usuario AS u ON u.id = a.actor_id
            ORDER BY a.creada_en DESC LIMIT %s
            """,
            (limite,),
        )

    def enviar_mensaje_cliente(self, cliente_id, contenido):
        admin = self._uno(
            """
            SELECT id FROM viajes_aventura.usuario
            WHERE rol = 'administrador' AND activo
            ORDER BY id LIMIT 1
            """
        )
        if admin is None:
            return None
        fila = self._uno(
            """
            INSERT INTO viajes_aventura.mensaje (remitente_id, destinatario_id, contenido)
            VALUES (%s, %s, %s)
            RETURNING id
            """,
            (cliente_id, admin["id"], contenido),
        )
        self.registrar_auditoria(
            cliente_id, "enviar_mensaje", "mensaje", fila["id"], {"destinatario_id": admin["id"]}
        )
        return fila["id"]

    def enviar_respuesta_admin(self, admin_id, cliente_id, contenido):
        cliente = self._uno(
            "SELECT id FROM viajes_aventura.usuario WHERE id = %s AND rol = 'cliente'",
            (cliente_id,),
        )
        if cliente is None:
            raise ValueError("No se encontró la cuenta de cliente.")
        fila = self._uno(
            """
            INSERT INTO viajes_aventura.mensaje (remitente_id, destinatario_id, contenido)
            VALUES (%s, %s, %s)
            RETURNING id
            """,
            (admin_id, cliente_id, contenido),
        )
        self.registrar_auditoria(
            admin_id, "responder_mensaje", "mensaje", fila["id"], {"cliente_id": cliente_id}
        )
        return fila["id"]

    def mensajes_cliente(self, cliente_id):
        return self._varios(
            """
            SELECT m.id, m.remitente_id, u.nombre AS remitente, u.rol AS rol_remitente,
                   m.contenido, m.enviado_en
            FROM viajes_aventura.mensaje AS m
            JOIN viajes_aventura.usuario AS u ON u.id = m.remitente_id
            JOIN viajes_aventura.usuario AS otro
              ON otro.id = CASE
                    WHEN m.remitente_id = %s THEN m.destinatario_id
                    ELSE m.remitente_id
                 END
            WHERE (m.remitente_id = %s OR m.destinatario_id = %s)
              AND otro.rol = 'administrador'
            ORDER BY m.enviado_en, m.id
            """,
            (cliente_id, cliente_id, cliente_id),
        )

    def conversaciones_admin(self, admin_id):
        return self._varios(
            """
            SELECT cliente.id AS cliente_id, cliente.nombre, cliente.usuario,
                   COUNT(m.id) AS cantidad_mensajes,
                   MAX(m.enviado_en) AS ultimo_envio,
                   (ARRAY_AGG(m.contenido ORDER BY m.enviado_en DESC, m.id DESC))[1]
                       AS ultimo_mensaje,
                   COUNT(*) FILTER (
                       WHERE m.destinatario_id = %s
                   ) AS recibidos_por_este_admin
            FROM viajes_aventura.usuario AS cliente
            JOIN viajes_aventura.mensaje AS m
              ON m.remitente_id = cliente.id OR m.destinatario_id = cliente.id
            JOIN viajes_aventura.usuario AS otro
              ON otro.id = CASE
                    WHEN m.remitente_id = cliente.id THEN m.destinatario_id
                    ELSE m.remitente_id
                 END
            WHERE cliente.rol = 'cliente'
              AND otro.rol = 'administrador'
            GROUP BY cliente.id
            ORDER BY MAX(m.enviado_en) DESC
            """,
            (admin_id,),
        )

    def conversacion_admin(self, cliente_id):
        return self._varios(
            """
            SELECT m.id, m.remitente_id, u.nombre AS remitente, u.rol AS rol_remitente,
                   m.contenido, m.enviado_en
            FROM viajes_aventura.mensaje AS m
            JOIN viajes_aventura.usuario AS u ON u.id = m.remitente_id
            JOIN viajes_aventura.usuario AS otro
              ON otro.id = CASE
                    WHEN m.remitente_id = %s THEN m.destinatario_id
                    ELSE m.remitente_id
                 END
            WHERE (m.remitente_id = %s OR m.destinatario_id = %s)
              AND otro.rol = 'administrador'
            ORDER BY m.enviado_en, m.id
            """,
            (cliente_id, cliente_id, cliente_id),
        )

    def reservas(self, usuario_id=None):
        sql = """
            SELECT r.id, r.usuario_id, u.nombre AS cliente, r.paquete_id,
                   r.paquete_nombre AS paquete, r.fecha_inicio, r.fecha_fin,
                   r.cantidad_personas, r.costo_total, r.estado, r.creada_en
            FROM viajes_aventura.reserva AS r
            JOIN viajes_aventura.usuario AS u ON u.id = r.usuario_id
        """
        parametros = ()
        if usuario_id is not None:
            sql += " WHERE r.usuario_id = %s"
            parametros = (usuario_id,)
        sql += " ORDER BY r.creada_en DESC"
        return self._varios(sql, parametros)
