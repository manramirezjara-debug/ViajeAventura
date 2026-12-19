CREATE SCHEMA IF NOT EXISTS viajes_aventura;

CREATE TABLE IF NOT EXISTS viajes_aventura.usuario (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre TEXT NOT NULL CHECK (LENGTH(TRIM(nombre)) > 0),
    correo TEXT NOT NULL,
    usuario TEXT NOT NULL CHECK (LENGTH(TRIM(usuario)) > 0),
    contrasena_hash TEXT NOT NULL,
    rol TEXT NOT NULL,
    activo BOOLEAN NOT NULL DEFAULT TRUE,
    creado_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE UNIQUE INDEX IF NOT EXISTS usuario_nombre_ci_unico
    ON viajes_aventura.usuario (LOWER(usuario));
CREATE UNIQUE INDEX IF NOT EXISTS usuario_correo_ci_unico
    ON viajes_aventura.usuario (LOWER(correo));

CREATE TABLE IF NOT EXISTS viajes_aventura.destino (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre TEXT NOT NULL CHECK (LENGTH(TRIM(nombre)) > 0),
    ciudad TEXT NOT NULL CHECK (LENGTH(TRIM(ciudad)) > 0),
    pais TEXT NOT NULL CHECK (LENGTH(TRIM(pais)) > 0),
    descripcion TEXT NOT NULL CHECK (LENGTH(TRIM(descripcion)) > 0),
    activo BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS viajes_aventura.paquete (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre TEXT NOT NULL CHECK (LENGTH(TRIM(nombre)) > 0),
    descripcion TEXT NOT NULL CHECK (LENGTH(TRIM(descripcion)) > 0),
    fecha_inicio DATE NOT NULL,
    fecha_fin DATE NOT NULL,
    costo NUMERIC(12, 2) NOT NULL CHECK (costo > 0 AND costo <> 'NaN'::NUMERIC),
    cupos_totales INTEGER NOT NULL CHECK (cupos_totales > 0),
    cupos_disponibles INTEGER NOT NULL CHECK (
        cupos_disponibles >= 0 AND cupos_disponibles <= cupos_totales
    ),
    activo BOOLEAN NOT NULL DEFAULT TRUE,
    CHECK (fecha_fin >= fecha_inicio)
);

CREATE TABLE IF NOT EXISTS viajes_aventura.paquete_destino (
    paquete_id BIGINT NOT NULL REFERENCES viajes_aventura.paquete(id) ON DELETE CASCADE,
    destino_id BIGINT NOT NULL REFERENCES viajes_aventura.destino(id) ON DELETE RESTRICT,
    PRIMARY KEY (paquete_id, destino_id)
);

CREATE TABLE IF NOT EXISTS viajes_aventura.reserva (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    usuario_id BIGINT NOT NULL REFERENCES viajes_aventura.usuario(id) ON DELETE RESTRICT,
    paquete_id BIGINT NOT NULL REFERENCES viajes_aventura.paquete(id) ON DELETE RESTRICT,
    paquete_nombre TEXT NOT NULL,
    fecha_inicio DATE NOT NULL,
    fecha_fin DATE NOT NULL,
    cantidad_personas INTEGER NOT NULL CHECK (cantidad_personas > 0),
    costo_total NUMERIC(24, 2) NOT NULL CHECK (costo_total > 0),
    estado TEXT NOT NULL DEFAULT 'pendiente',
    creada_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS reserva_usuario_fecha_idx
    ON viajes_aventura.reserva (usuario_id, creada_en DESC);

ALTER TABLE viajes_aventura.usuario
    ADD COLUMN IF NOT EXISTS activo BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE viajes_aventura.destino
    ADD COLUMN IF NOT EXISTS activo BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE viajes_aventura.paquete
    ADD COLUMN IF NOT EXISTS activo BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE viajes_aventura.reserva
    ADD COLUMN IF NOT EXISTS paquete_nombre TEXT;
ALTER TABLE viajes_aventura.reserva
    ADD COLUMN IF NOT EXISTS fecha_inicio DATE;
ALTER TABLE viajes_aventura.reserva
    ADD COLUMN IF NOT EXISTS fecha_fin DATE;
ALTER TABLE viajes_aventura.reserva
    ADD COLUMN IF NOT EXISTS estado TEXT NOT NULL DEFAULT 'pendiente';

UPDATE viajes_aventura.reserva AS r
SET paquete_nombre = p.nombre,
    fecha_inicio = p.fecha_inicio,
    fecha_fin = p.fecha_fin
FROM viajes_aventura.paquete AS p
WHERE p.id = r.paquete_id
  AND (r.paquete_nombre IS NULL OR r.fecha_inicio IS NULL OR r.fecha_fin IS NULL);

ALTER TABLE viajes_aventura.reserva
    ALTER COLUMN paquete_nombre SET NOT NULL,
    ALTER COLUMN fecha_inicio SET NOT NULL,
    ALTER COLUMN fecha_fin SET NOT NULL,
    ALTER COLUMN estado SET DEFAULT 'pendiente';

ALTER TABLE viajes_aventura.usuario
    DROP CONSTRAINT IF EXISTS usuario_rol_check;
ALTER TABLE viajes_aventura.usuario
    DROP CONSTRAINT IF EXISTS usuario_rol_valido;
ALTER TABLE viajes_aventura.usuario
    ADD CONSTRAINT usuario_rol_valido
    CHECK (rol IN ('administrador', 'empleado', 'cliente'));

ALTER TABLE viajes_aventura.reserva
    DROP CONSTRAINT IF EXISTS reserva_estado_check;
ALTER TABLE viajes_aventura.reserva
    DROP CONSTRAINT IF EXISTS reserva_estado_valido;
ALTER TABLE viajes_aventura.reserva
    ADD CONSTRAINT reserva_estado_valido
    CHECK (estado IN ('pendiente', 'confirmada', 'cancelada'));

CREATE TABLE IF NOT EXISTS viajes_aventura.auditoria (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    actor_id BIGINT REFERENCES viajes_aventura.usuario(id) ON DELETE SET NULL,
    accion TEXT NOT NULL,
    entidad TEXT NOT NULL,
    entidad_id BIGINT,
    detalle JSONB NOT NULL DEFAULT '{}'::JSONB,
    creada_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS auditoria_fecha_idx
    ON viajes_aventura.auditoria (creada_en DESC);

CREATE TABLE IF NOT EXISTS viajes_aventura.mensaje (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    remitente_id BIGINT NOT NULL REFERENCES viajes_aventura.usuario(id) ON DELETE RESTRICT,
    destinatario_id BIGINT NOT NULL REFERENCES viajes_aventura.usuario(id) ON DELETE RESTRICT,
    contenido TEXT NOT NULL CHECK (
        LENGTH(TRIM(contenido)) BETWEEN 1 AND 2000
    ),
    enviado_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (remitente_id <> destinatario_id)
);

CREATE INDEX IF NOT EXISTS mensaje_destinatario_fecha_idx
    ON viajes_aventura.mensaje (destinatario_id, enviado_en DESC);
CREATE INDEX IF NOT EXISTS mensaje_remitente_fecha_idx
    ON viajes_aventura.mensaje (remitente_id, enviado_en DESC);
