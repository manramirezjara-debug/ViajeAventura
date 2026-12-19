"""Modelos de cuenta asociados a los roles del sistema."""
from collections.abc import Mapping
from dataclasses import dataclass
from typing import ClassVar


@dataclass(frozen=True)
class Cuenta(Mapping):
    id: int
    nombre: str
    correo: str
    usuario: str
    activo: bool

    ROL: ClassVar[str] = ""

    @property
    def rol(self):
        return self.ROL

    def __getitem__(self, clave):
        if clave == "rol":
            return self.rol
        if clave in ("id", "nombre", "correo", "usuario", "activo"):
            return getattr(self, clave)
        raise KeyError(clave)

    def __iter__(self):
        return iter(("id", "nombre", "correo", "usuario", "rol", "activo"))

    def __len__(self):
        return 6


class Cliente(Cuenta):
    ROL = "cliente"


class Empleado(Cuenta):
    ROL = "empleado"


class Administrador(Cuenta):
    ROL = "administrador"


_CLASES_POR_ROL = {
    Cliente.ROL: Cliente,
    Empleado.ROL: Empleado,
    Administrador.ROL: Administrador,
}


def cuenta_desde_fila(fila):
    """Construye la clase concreta correspondiente al rol guardado en la base."""
    if isinstance(fila, Cuenta):
        return fila
    try:
        clase = _CLASES_POR_ROL[fila["rol"]]
        return clase(
            id=fila["id"],
            nombre=fila["nombre"],
            correo=fila["correo"],
            usuario=fila["usuario"],
            activo=fila["activo"],
        )
    except KeyError as error:
        raise ValueError("La cuenta contiene un rol o datos no válidos.") from error
