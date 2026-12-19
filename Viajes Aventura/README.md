# Viajes Aventura

Aplicación web en Python para demostrar el catálogo de destinos y paquetes turísticos,
el registro e inicio de sesión de clientes, las reservas y su historial. La interfaz
se renderiza en el servidor; no hay integraciones con servicios externos ni una API
REST pública.

## Requisitos

- Python 3.11 o posterior.
- Acceso a la misma instancia PostgreSQL ya configurada para el proyecto.

Desde esta carpeta del proyecto:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Conserva el `.env` local existente. Debe contener `DB_HOST`, `DB_PORT`, `DB_NAME`,
`DB_USER`, `DB_PASSWORD` y `DB_SSLMODE`. No copies encima de un `.env` que ya
contenga credenciales. `.env.example` muestra las variables esperadas.

## Inicializar y ejecutar

```powershell
python main.py --inicializar
python main.py
```

Abre <http://127.0.0.1:5000>. La inicialización crea únicamente el esquema
`viajes_aventura` dentro de la base configurada; no elimina ni modifica otros esquemas
ni sus datos. Se puede ejecutar de nuevo sin borrar los registros.

El registro público siempre crea una cuenta de cliente. Para crear el administrador
inicial en una instalación sin administradores, ejecuta desde la terminal:

```powershell
python main.py --crear-admin
```

La cuenta se crea de forma interactiva y su contraseña no se muestra en pantalla.
Después, el administrador puede crear cuentas de empleado y asignar o cambiar roles
desde **Cuentas**. El sistema impide desactivar o degradar al último administrador
activo, y tampoco permite que una persona cambie su propio rol.

## Responsabilidades por rol

- **Visitante:** explora destinos y paquetes públicos y puede registrarse. Las tarifas
  mostradas son públicas; la disponibilidad exacta se muestra al iniciar sesión.
- **Cliente:** reserva y consulta únicamente su historial. Puede cancelar antes de la
  fecha de inicio; la cancelación libera cupos.
- **Empleado:** consulta todas las reservas y disponibilidad, confirma o cancela
  reservas y ajusta cupos, sin cambiar precios o destinos.
- **Administrador:** gestiona el catálogo, las cuentas y roles, consulta todas las
  reservas y revisa auditoría. Destinos y paquetes se desactivan en vez de borrarse.
  Los usuarios se desactivan, no se eliminan.

La página pública **Trabaja con nosotros** presenta las vacantes de **Gerente de
Operaciones** (Administrador) y **Agente de Viajes** (Empleado). Al iniciar sesión
como administrador, los botones de cada vacante abren el alta de cuentas con el rol
correspondiente ya seleccionado.

En ese mismo apartado, un cliente con sesión puede enviar mensajes privados al
administrador y consultar la conversación. Los administradores responden desde
**Mensajes**; empleados y otros clientes no pueden acceder a conversaciones ajenas.
Los mensajes se guardan en PostgreSQL.

Los cambios importantes se registran en la tabla de auditoría. Las reservas guardan
una copia del nombre y las fechas del paquete para mantener su historial cuando el
catálogo se actualiza.

La clave para firmar las sesiones se puede definir como `FLASK_SECRET_KEY` (mínimo
32 caracteres). Si no está configurada, se genera una clave persistente en la carpeta
local de datos de la aplicación de Windows, fuera del proyecto. Para producción configura una clave secreta,
HTTPS y `COOKIE_SECURE=true`; el servidor incluido está destinado a demostraciones
locales y solo escucha en `127.0.0.1`.

## Funcionalidades implementadas

- Registro de clientes y autenticación con hashes PBKDF2; el administrador inicial
  se crea mediante el comando local `--crear-admin`.
- Las cuentas se representan en Python mediante una clase base `Cuenta` y clases
  específicas `Cliente`, `Empleado` y `Administrador`, según su rol persistido.
- Gestión por roles de destinos y paquetes con varios destinos, fechas, costo y cupos.
- Reservas transaccionales pendientes de confirmación por el empleado.
- Cancelación del cliente antes del viaje y liberación de cupos.
- Historial propio para clientes, bandeja de operación para empleados y administradores.
- Desactivación lógica de destinos, paquetes y cuentas, más revisión de auditoría.
- Autorización por rol, consultas SQL parametrizadas, validación de datos y protección
  CSRF en formularios.
- Persistencia en el PostgreSQL configurado por `.env`; no se usa una base paralela
  para los datos de viaje.

## Pruebas locales

```powershell
python verificaciones.py
```

Estas pruebas verifican la interfaz, el control CSRF y la autorización sin conectarse
a PostgreSQL. Las operaciones persistentes requieren que la instancia PostgreSQL y
el esquema estén disponibles.
