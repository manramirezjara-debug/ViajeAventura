"""Inicio de Viajes Aventura."""
import argparse
import os
from getpass import getpass
from pathlib import Path

from repositorio.conexion import obtener_conexion
from servicios import GestionViajes


def inicializar_base():
    esquema = Path(__file__).resolve().parent / "datos" / "viajes_schema.sql"
    with obtener_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute(esquema.read_text(encoding="utf-8"))


def cargar_variables_entorno(ruta):
    if not ruta.is_file():
        return
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#"):
            continue
        clave, separador, valor = linea.partition("=")
        if separador and clave.strip():
            valor = valor.strip()
            if len(valor) >= 2 and valor[0] == valor[-1] and valor[0] in "'\"":
                valor = valor[1:-1]
            os.environ.setdefault(clave.strip(), valor)


def main():
    cargar_variables_entorno(Path(__file__).resolve().parent / ".env")
    parser = argparse.ArgumentParser(description="Aplicación web de Viajes Aventura")
    parser.add_argument(
        "--inicializar",
        action="store_true",
        help="Crear las tablas de Viajes Aventura en la base PostgreSQL configurada",
    )
    parser.add_argument(
        "--crear-admin",
        action="store_true",
        help="Crear el administrador inicial si todavía no existe uno",
    )
    args = parser.parse_args()

    if args.inicializar:
        inicializar_base()
        print("Esquema de Viajes Aventura inicializado.")
        return

    if args.crear_admin:
        print("Creación segura del primer administrador.")
        datos = (
            input("Nombre completo: ").strip(),
            input("Correo: ").strip(),
            input("Usuario: ").strip(),
        )
        contrasena = getpass("Contraseña (mínimo 8 caracteres): ")
        repetida = getpass("Repite la contraseña: ")
        if contrasena != repetida:
            raise SystemExit("Las contraseñas no coinciden.")
        GestionViajes().crear_administrador_inicial(*datos, contrasena)
        print("Administrador creado. El registro público solo crea cuentas de cliente.")
        return

    from webapp import app

    app.run(
        host="127.0.0.1",
        port=5000,
        debug=False,
    )


if __name__ == "__main__":
    main()
