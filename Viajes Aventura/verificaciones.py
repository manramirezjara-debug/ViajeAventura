"""Pruebas locales de rutas y controles web, sin conexión a PostgreSQL."""
import unittest
from datetime import date
from unittest.mock import patch

import webapp
from cuentas import Administrador, Cliente, Empleado, cuenta_desde_fila
from servicios import GestionViajes


class AplicacionWebTest(unittest.TestCase):
    def setUp(self):
        webapp.app.config.update(TESTING=True, SECRET_KEY="prueba-" + ("x" * 40))
        self.cliente = webapp.app.test_client()

    def iniciar_sesion_falsa(self, usuario):
        with self.cliente.session_transaction() as sesion:
            sesion["usuario_id"] = usuario["id"]
        return patch.object(webapp.gestion, "usuario_actual", return_value=usuario)

    def token_csrf(self):
        with patch.object(webapp.gestion, "paquetes", return_value=[]):
            respuesta = self.cliente.get("/")
        self.assertEqual(respuesta.status_code, 200)
        with self.cliente.session_transaction() as sesion:
            return sesion["_csrf_token"]

    def test_visitante_puede_ver_catalogo_publico(self):
        with (
            patch.object(webapp.gestion, "paquetes", return_value=[]),
            patch.object(webapp.gestion, "destinos", return_value=[]),
        ):
            self.assertEqual(self.cliente.get("/").status_code, 200)
            self.assertEqual(self.cliente.get("/destinos").status_code, 200)

    def test_pagina_de_empleos_muestra_cargos_y_restringe_creacion(self):
        visitante = self.cliente.get("/empleos")
        self.assertEqual(visitante.status_code, 200)
        texto_visitante = visitante.get_data(as_text=True)
        self.assertIn("Gerente de Operaciones", texto_visitante)
        self.assertIn("Agente de Viajes", texto_visitante)
        self.assertNotIn("/admin/cuentas?rol=administrador", texto_visitante)

        admin = {"id": 8, "nombre": "Admin", "rol": "administrador", "activo": True}
        sesion = self.iniciar_sesion_falsa(admin)
        with sesion:
            respuesta = self.cliente.get("/empleos")
        self.assertIn("/admin/cuentas?rol=administrador", respuesta.get_data(as_text=True))
        self.assertIn("/admin/cuentas?rol=empleado", respuesta.get_data(as_text=True))

    def test_cliente_autenticado_ve_apartado_de_busqueda_de_empleados(self):
        cliente = {"id": 7, "nombre": "Cliente", "rol": "cliente", "activo": True}
        sesion = self.iniciar_sesion_falsa(cliente)
        with sesion, patch.object(webapp.gestion, "mensajes_cliente", return_value=[]):
            respuesta = self.cliente.get("/empleos")
        self.assertEqual(respuesta.status_code, 200)
        contenido = respuesta.get_data(as_text=True)
        self.assertIn("Trabaja con nosotros", contenido)
        self.assertIn("Gerente de Operaciones", contenido)
        self.assertIn("Agente de Viajes", contenido)
        self.assertNotIn("/admin/cuentas?rol=empleado", contenido)
        self.assertIn("Escríbele directamente al administrador", contenido)
        self.assertIn('action="/empleos/mensajes"', contenido)

    def test_cliente_puede_enviar_mensaje_desde_el_apartado(self):
        cliente = {"id": 7, "nombre": "Cliente", "rol": "cliente", "activo": True}
        sesion = self.iniciar_sesion_falsa(cliente)
        with (
            sesion,
            patch.object(webapp.gestion, "mensajes_cliente", return_value=[]),
            patch.object(webapp.gestion, "enviar_mensaje_cliente") as enviar,
        ):
            self.cliente.get("/empleos")
            with self.cliente.session_transaction() as estado:
                token = estado["_csrf_token"]
            respuesta = self.cliente.post(
                "/empleos/mensajes",
                data={"_csrf_token": token, "contenido": "Necesito ayuda con una reserva."},
            )
        self.assertEqual(respuesta.status_code, 302)
        enviar.assert_called_once_with(cliente, "Necesito ayuda con una reserva.")

    def test_empleado_no_puede_usar_chat_de_cliente(self):
        empleado = {"id": 9, "nombre": "Agente", "rol": "empleado", "activo": True}
        sesion = self.iniciar_sesion_falsa(empleado)
        with sesion:
            self.cliente.get("/empleos")
            with self.cliente.session_transaction() as estado:
                token = estado["_csrf_token"]
            respuesta = self.cliente.post(
                "/empleos/mensajes",
                data={"_csrf_token": token, "contenido": "Mensaje indebido"},
            )
        self.assertEqual(respuesta.status_code, 403)

    def test_cargo_seleccionado_prefija_rol_en_alta_de_cuenta(self):
        admin = {"id": 8, "nombre": "Admin", "rol": "administrador", "activo": True}
        sesion = self.iniciar_sesion_falsa(admin)
        with sesion, patch.object(webapp.gestion, "usuarios", return_value=[]):
            respuesta = self.cliente.get("/admin/cuentas?rol=empleado")
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn(
            '<option value="empleado" selected>Empleado / Agente de Viajes</option>',
            respuesta.get_data(as_text=True),
        )

    def test_post_rechaza_token_csrf_ausente(self):
        respuesta = self.cliente.post("/ingresar", data={"usuario": "ana"})
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn(b"sesi\xc3\xb3n del formulario venci\xc3\xb3", respuesta.data.lower())

    def test_login_no_revela_si_existe_usuario(self):
        token = self.token_csrf()
        with patch.object(webapp.gestion, "autenticar", return_value=None):
            respuesta = self.cliente.post(
                "/ingresar",
                data={"_csrf_token": token, "usuario": "inexistente", "contrasena": "incorrecta"},
            )
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn(b"Usuario o contrase\xc3\xb1a incorrectos.", respuesta.data)

    def test_cliente_no_accede_a_gestion_de_destinos_ni_operacion(self):
        usuario = {"id": 7, "nombre": "Cliente", "rol": "cliente", "activo": True}
        sesion = self.iniciar_sesion_falsa(usuario)
        with sesion:
            self.assertEqual(self.cliente.get("/admin/destinos").status_code, 403)
            self.assertEqual(self.cliente.get("/operacion/reservas").status_code, 403)

    def test_empleado_no_accede_a_gestion_de_catalogo_o_cuentas(self):
        usuario = {"id": 9, "nombre": "Operador", "rol": "empleado", "activo": True}
        sesion = self.iniciar_sesion_falsa(usuario)
        with sesion:
            self.assertEqual(self.cliente.get("/admin/paquetes").status_code, 403)
            self.assertEqual(self.cliente.get("/admin/cuentas").status_code, 403)
            with patch.object(webapp.gestion, "paquetes", return_value=[]):
                self.assertEqual(self.cliente.get("/operacion/paquetes").status_code, 200)

    def test_admin_puede_renderizar_edicion_de_paquete_con_destinos(self):
        usuario = {"id": 8, "nombre": "Admin", "rol": "administrador", "activo": True}
        destino = {"id": 3, "nombre": "Valparaíso", "pais": "Chile", "activo": True}
        paquete = {
            "id": 5,
            "nombre": "Costa",
            "descripcion": "Viaje de costa",
            "fecha_inicio": date(2030, 1, 10),
            "fecha_fin": date(2030, 1, 12),
            "costo": 100,
            "cupos_totales": 10,
            "cupos_disponibles": 10,
            "activo": True,
            "destinos": [{"id": 3, "nombre": "Valparaíso", "pais": "Chile"}],
        }
        sesion = self.iniciar_sesion_falsa(usuario)
        with (
            sesion,
            patch.object(webapp.gestion, "paquetes", return_value=[paquete]),
            patch.object(webapp.gestion, "destinos", return_value=[destino]),
        ):
            respuesta = self.cliente.get("/admin/paquetes/5/editar")
        self.assertEqual(respuesta.status_code, 200)
        self.assertRegex(
            respuesta.get_data(as_text=True),
            r'name="destino_ids" value="3"\s+checked',
        )

    def test_paginas_de_administracion_y_operacion_renderizan(self):
        admin = {"id": 8, "nombre": "Admin", "rol": "administrador", "activo": True}
        sesion = self.iniciar_sesion_falsa(admin)
        with (
            sesion,
            patch.object(webapp.gestion, "destinos", return_value=[]),
            patch.object(webapp.gestion, "paquetes", return_value=[]),
            patch.object(webapp.gestion, "usuarios", return_value=[]),
            patch.object(webapp.gestion, "auditoria", return_value=[]),
            patch.object(webapp.gestion, "reservas", return_value=[]),
            patch.object(webapp.gestion, "conversaciones_admin", return_value=[]),
        ):
            for ruta in (
                "/admin/destinos",
                "/admin/paquetes",
                "/admin/cuentas",
                "/admin/auditoria",
                "/admin/mensajes",
                "/operacion/paquetes",
                "/operacion/reservas",
                "/reservas",
            ):
                with self.subTest(ruta=ruta):
                    self.assertEqual(self.cliente.get(ruta).status_code, 200)

    def test_servicio_impide_que_cliente_administre_catalogo(self):
        cliente = {"id": 2, "rol": "cliente", "activo": True}
        with self.assertRaises(PermissionError):
            GestionViajes().guardar_destino(cliente, None, "A", "B", "C", "D")
        with self.assertRaises(PermissionError):
            GestionViajes().crear_usuario_admin(cliente, "A", "a@b.cl", "abc", "12345678", "empleado")

    def test_registro_publico_siempre_asigna_rol_cliente(self):
        resultado = {
            "id": 14,
            "nombre": "Cliente",
            "correo": "cliente@example.com",
            "usuario": "cliente14",
            "rol": "cliente",
            "activo": True,
        }
        conexion = object()
        with (
            patch("servicios.obtener_conexion") as obtener_conexion,
            patch("servicios.ViajesRepositorio") as repositorio,
        ):
            obtener_conexion.return_value.__enter__.return_value = conexion
            repositorio.return_value.crear_usuario.return_value = resultado
            usuario = GestionViajes().registrar(
                "Cliente", "cliente@example.com", "cliente14", "clave-segura-123"
            )
        self.assertIsInstance(usuario, Cliente)
        self.assertEqual(usuario["rol"], "cliente")
        repositorio.return_value.crear_usuario.assert_called_once()
        self.assertEqual(repositorio.return_value.crear_usuario.call_args.args[4], "cliente")

    def test_cuentas_se_convierten_a_clases_segun_su_rol(self):
        datos_base = {
            "id": 1,
            "nombre": "Cuenta",
            "correo": "cuenta@example.com",
            "usuario": "cuenta",
            "activo": True,
        }
        cuentas = (
            (cuenta_desde_fila({**datos_base, "rol": "cliente"}), Cliente),
            (cuenta_desde_fila({**datos_base, "rol": "empleado"}), Empleado),
            (cuenta_desde_fila({**datos_base, "rol": "administrador"}), Administrador),
        )
        for cuenta, clase in cuentas:
            with self.subTest(clase=clase.__name__):
                self.assertIsInstance(cuenta, clase)
                self.assertEqual(cuenta["rol"], clase.ROL)
                self.assertEqual(cuenta["id"], datos_base["id"])

    def test_paquete_rechaza_rango_de_fechas_invertido(self):
        admin = {"id": 1, "rol": "administrador", "activo": True}
        with self.assertRaisesRegex(ValueError, "no puede ser anterior"):
            GestionViajes().guardar_paquete(
                admin, None, "Costa", "Viaje", "2030-01-12", "2030-01-10",
                "100", "10", ["3"],
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
