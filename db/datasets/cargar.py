"""Loads the sample datasets into the analyzed database, each in its own schema.

Usage (from consulta-datos/):
    uv run python db/datasets/cargar.py              # all
    uv run python db/datasets/cargar.py pagila empleo

Each dataset goes through a temporary database so its script cannot touch `consulta_datos`:

    .sql script  ->  tmp_<nombre> database (public schema)  ->  rename public to <nombre>
                 ->  pg_dump of that schema  ->  consulta_datos.<nombre>  ->  read permissions

Connects as superuser using the standard libpq variables (PGHOST, PGPORT, PGUSER,
PGPASSWORD).
The psql and pg_dump binaries are looked up in PG_BIN or, if not set, in the PATH.
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

AQUI = Path(__file__).parent
DESCARGAS = AQUI / "descargas"
BASE_DESTINO = "consulta_datos"
LECTOR = "consulta_lector"


# --- Cleaning up the original scripts -------------------------------------------------------
# Downloaded files are never edited: an in-memory copy is cleaned before running it.


def limpiar_chinook(texto: str) -> str:
    # The script creates its own database and connects to it; here we are already in the temp one.
    return re.sub(r"(?im)^\s*(DROP DATABASE|CREATE DATABASE|\\c\s).*$", "", texto)


def _sin_cambios(texto: str) -> str:
    return texto


# --- Dataset catalog ------------------------------------------------------------------------


@dataclass(frozen=True)
class Dataset:
    nombre: str  # also the schema name in consulta_datos
    descripcion: str  # stored as COMMENT ON SCHEMA: the agent uses it to pick a dataset
    archivos: Callable[[], list[Path]]
    limpiar: Callable[[str], str] = _sin_cambios


def _archivos(*rutas: str) -> Callable[[], list[Path]]:
    return lambda: [DESCARGAS / r for r in rutas]


def _empleo() -> list[Path]:
    from generar_empleo import generar  # local generator, in this same folder

    return [generar(AQUI / "generados" / "empleo.sql")]


DATASETS = {
    d.nombre: d
    for d in (
        Dataset(
            "empleo",
            "Mercado laboral (sintético): empresas, vacantes, habilidades requeridas, ciudades, "
            "candidatos y postulaciones con su estado. Salarios, modalidad y seniority.",
            _empleo,
        ),
        Dataset(
            "pagila",
            "Cadena de alquiler de películas (DVD): películas, actores, categorías, inventario, "
            "tiendas, empleados, clientes, alquileres y pagos.",
            # Pinned version: since 4.x Pagila uses PostgreSQL 18 functions and pgvector.
            _archivos("pagila-v3.1.0/pagila-schema.sql", "pagila-v3.1.0/pagila-data.sql"),
        ),
        Dataset(
            "chinook",
            "Tienda de música digital: artistas, álbumes, canciones, géneros, listas de "
            "reproducción, clientes, empleados y facturas de venta.",
            _archivos("chinook/Chinook_PostgreSql.sql"),
            limpiar_chinook,
        ),
        Dataset(
            "northwind",
            "Distribuidora de alimentos: productos, categorías, proveedores, clientes, pedidos "
            "y su detalle, empleados, territorios y transportistas.",
            _archivos("northwind/northwind.sql"),
        ),
    )
}


# --- PostgreSQL -----------------------------------------------------------------------------


def _entorno() -> dict[str, str]:
    env = dict(os.environ, PGCLIENTENCODING="UTF8")
    env.setdefault("PGHOST", "localhost")
    env.setdefault("PGUSER", "postgres")
    return env


def _binario(nombre: str) -> str:
    carpeta = os.environ.get("PG_BIN")
    ruta = shutil.which(nombre, path=carpeta) if carpeta else shutil.which(nombre)
    if not ruta:
        sys.exit(f"No encuentro {nombre}. Define PG_BIN con la carpeta bin de PostgreSQL.")
    return ruta


def _psql(base: str, *, sql: str | None = None, archivo: Path | None = None) -> None:
    # Loose SQL goes through standard input in UTF-8: as an argument (-c), Windows would
    # convert it to the local code page and accents would break.
    cmd = [_binario("psql"), "-X", "-q", "-v", "ON_ERROR_STOP=1", "-d", base]
    cmd += ["-f", "-" if sql is not None else str(archivo)]
    env = dict(_entorno(), PGOPTIONS="-c client_min_messages=warning")
    entrada = sql.encode("utf-8") if sql is not None else None
    subprocess.run(cmd, env=env, input=entrada, check=True, stdout=subprocess.DEVNULL)


def _id(nombre: str) -> str:
    """Quoted SQL identifier. Names come from the catalog, but they are not trusted."""
    return '"' + nombre.replace('"', '""') + '"'


def cargar(d: Dataset, carpeta_tmp: Path) -> None:
    tmp = f"tmp_{d.nombre}"
    esquema = _id(d.nombre)
    print(f"[{d.nombre}] preparando base temporal {tmp}")
    _psql("postgres", sql=f"DROP DATABASE IF EXISTS {_id(tmp)}")
    _psql("postgres", sql=f"CREATE DATABASE {_id(tmp)} ENCODING 'UTF8' TEMPLATE template0")
    try:
        for original in d.archivos():
            print(f"[{d.nombre}] ejecutando {original.name}")
            limpio = carpeta_tmp / f"{d.nombre}-{original.name}"
            limpio.write_text(d.limpiar(original.read_text(encoding="utf-8")), encoding="utf-8")
            _psql(tmp, archivo=limpio)

        _psql(tmp, sql=f"ALTER SCHEMA public RENAME TO {esquema}")
        volcado = carpeta_tmp / f"{d.nombre}.dump.sql"
        subprocess.run(
            [
                _binario("pg_dump"),
                "-d",
                tmp,
                "-n",
                d.nombre,
                "--no-owner",
                "--no-privileges",
                "-f",
                str(volcado),
            ],
            env=_entorno(),
            check=True,
        )

        print(f"[{d.nombre}] copiando a {BASE_DESTINO}.{d.nombre}")
        _psql(BASE_DESTINO, sql=f"DROP SCHEMA IF EXISTS {esquema} CASCADE")
        _psql(BASE_DESTINO, archivo=volcado)
        _psql(BASE_DESTINO, sql=_permisos(d))
    finally:
        _psql("postgres", sql=f"DROP DATABASE IF EXISTS {_id(tmp)}")
    print(f"[{d.nombre}] listo")


def _permisos(d: Dataset) -> str:
    esquema = _id(d.nombre)
    descripcion = d.descripcion.replace("'", "''")
    return f"""
        COMMENT ON SCHEMA {esquema} IS '{descripcion}';
        GRANT USAGE ON SCHEMA {esquema} TO {LECTOR};
        GRANT SELECT ON ALL TABLES IN SCHEMA {esquema} TO {LECTOR};
        ALTER DEFAULT PRIVILEGES IN SCHEMA {esquema} GRANT SELECT ON TABLES TO {LECTOR};
        -- Las funciones SECURITY DEFINER corren como su dueño: el lector no debe poder llamarlas.
        DO $$
        DECLARE f regprocedure;
        BEGIN
          FOR f IN SELECT p.oid FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
                   WHERE n.nspname = '{d.nombre}' AND p.prosecdef
          LOOP
            EXECUTE format('REVOKE EXECUTE ON FUNCTION %s FROM PUBLIC', f);
          END LOOP;
        END $$;
    """


def main(nombres: list[str]) -> None:
    desconocidos = [n for n in nombres if n not in DATASETS]
    if desconocidos:
        sys.exit(
            f"Datasets desconocidos: {', '.join(desconocidos)}. Opciones: {', '.join(DATASETS)}"
        )
    sys.path.insert(0, str(AQUI))
    with tempfile.TemporaryDirectory(prefix="datasets-") as carpeta:
        for nombre in nombres or list(DATASETS):
            cargar(DATASETS[nombre], Path(carpeta))


if __name__ == "__main__":
    main(sys.argv[1:])
