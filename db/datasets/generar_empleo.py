"""Generates the synthetic `empleo` dataset (job market) as a SQL script.

The data is made up but with realistic proportions, and the seed is fixed: every run
produces exactly the same file. That makes it possible to write evaluations with expected results.

Direct usage (normally called by cargar.py):
    uv run python db/datasets/generar_empleo.py   # writes db/datasets/generados/empleo.sql
"""

import random
from datetime import date, timedelta
from pathlib import Path

SEMILLA = 2026
INICIO = date(2025, 1, 1)
FIN = date(2026, 10, 31)

N_EMPRESAS = 80
N_VACANTES = 1500
N_CANDIDATOS = 3000
N_POSTULACIONES = 12000

# --- Base catalogs --------------------------------------------------------------------------

CIUDADES = [  # (city, country, relative weight of job openings)
    ("Ciudad de México", "México", 10),
    ("Guadalajara", "México", 5),
    ("Monterrey", "México", 5),
    ("Bogotá", "Colombia", 8),
    ("Medellín", "Colombia", 5),
    ("Cali", "Colombia", 2),
    ("Lima", "Perú", 6),
    ("Arequipa", "Perú", 1),
    ("Santiago", "Chile", 7),
    ("Valparaíso", "Chile", 1),
    ("Buenos Aires", "Argentina", 8),
    ("Córdoba", "Argentina", 3),
    ("Rosario", "Argentina", 2),
    ("Quito", "Ecuador", 2),
    ("Guayaquil", "Ecuador", 2),
    ("Montevideo", "Uruguay", 3),
    ("San José", "Costa Rica", 3),
    ("Ciudad de Panamá", "Panamá", 2),
    ("Santo Domingo", "República Dominicana", 2),
    ("Madrid", "España", 6),
    ("Barcelona", "España", 5),
    ("Valencia", "España", 2),
]

SECTORES = [
    "Tecnología",
    "Finanzas",
    "Salud",
    "Comercio minorista",
    "Logística",
    "Educación",
    "Manufactura",
    "Telecomunicaciones",
    "Consultoría",
    "Energía",
]

PREFIJOS = [
    "Nova",
    "Andes",
    "Pacífico",
    "Altura",
    "Cóndor",
    "Sol",
    "Río",
    "Delta",
    "Puma",
    "Faro",
    "Ceiba",
    "Brisa",
    "Quetzal",
    "Atlas",
    "Lumen",
    "Vértice",
    "Aurora",
    "Nexo",
]
SUFIJOS = {
    "Tecnología": ["Labs", "Software", "Digital", "Cloud"],
    "Finanzas": ["Capital", "Finanzas", "Pagos", "Banco"],
    "Salud": ["Salud", "Clínicas", "Farma", "Médica"],
    "Comercio minorista": ["Market", "Tiendas", "Retail", "Express"],
    "Logística": ["Logística", "Cargo", "Envíos", "Transportes"],
    "Educación": ["Academia", "Educa", "Campus", "Aprende"],
    "Manufactura": ["Industrial", "Manufacturas", "Metal", "Plásticos"],
    "Telecomunicaciones": ["Telecom", "Conecta", "Redes", "Móvil"],
    "Consultoría": ["Consultores", "Asesores", "Estrategia", "Partners"],
    "Energía": ["Energía", "Solar", "Eólica", "Power"],
}

HABILIDADES = {  # category -> skills
    "Lenguaje": ["Python", "Java", "JavaScript", "TypeScript", "C#", "Go", "SQL", "Kotlin", "PHP"],
    "Framework": [
        "React",
        "Angular",
        "Django",
        "FastAPI",
        "Spring Boot",
        ".NET",
        "Node.js",
        "Flutter",
    ],
    "Datos": ["Power BI", "Tableau", "Excel avanzado", "Spark", "Machine Learning", "Estadística"],
    "Nube": ["AWS", "Azure", "Google Cloud", "Docker", "Kubernetes", "Terraform"],
    "Gestión": [
        "Scrum",
        "Gestión de proyectos",
        "Atención al cliente",
        "Negociación",
        "Ventas consultivas",
    ],
    "Idioma": ["Inglés B2", "Inglés C1", "Portugués"],
    "Otra": ["Contabilidad", "SAP", "Logística de almacén", "Seguridad informática", "Diseño UX"],
}

AREAS = {  # area -> (possible titles, typical skills, base monthly salary in USD)
    "Desarrollo": (
        [
            "Desarrollador backend",
            "Desarrollador frontend",
            "Desarrollador full stack",
            "Desarrollador móvil",
            "Ingeniero de software",
        ],
        [
            "Python",
            "Java",
            "JavaScript",
            "TypeScript",
            "C#",
            "Go",
            "React",
            "Angular",
            "Django",
            "FastAPI",
            "Spring Boot",
            ".NET",
            "Node.js",
            "Flutter",
            "SQL",
            "Docker",
            "Inglés B2",
        ],
        2200,
    ),
    "Datos": (
        ["Analista de datos", "Científico de datos", "Ingeniero de datos", "Analista BI"],
        [
            "Python",
            "SQL",
            "Power BI",
            "Tableau",
            "Excel avanzado",
            "Spark",
            "Machine Learning",
            "Estadística",
            "Google Cloud",
            "Inglés B2",
        ],
        2300,
    ),
    "Infraestructura": (
        [
            "Ingeniero DevOps",
            "Administrador de nube",
            "Ingeniero SRE",
            "Especialista en ciberseguridad",
        ],
        [
            "AWS",
            "Azure",
            "Google Cloud",
            "Docker",
            "Kubernetes",
            "Terraform",
            "Seguridad informática",
            "Go",
            "Python",
            "Inglés C1",
        ],
        2600,
    ),
    "Producto y diseño": (
        ["Product manager", "Diseñador UX/UI", "Product owner"],
        ["Diseño UX", "Scrum", "Gestión de proyectos", "Inglés C1"],
        2400,
    ),
    "Ventas": (
        ["Ejecutivo de ventas", "Key account manager", "Representante comercial"],
        ["Ventas consultivas", "Negociación", "Excel avanzado", "Inglés B2", "Portugués"],
        1300,
    ),
    "Atención al cliente": (
        ["Agente de soporte", "Especialista de atención al cliente", "Coordinador de servicio"],
        ["Atención al cliente", "Excel avanzado", "Inglés B2", "Portugués"],
        900,
    ),
    "Finanzas y administración": (
        ["Analista contable", "Analista financiero", "Asistente administrativo", "Controller"],
        ["Contabilidad", "Excel avanzado", "SAP", "Power BI", "Inglés B2"],
        1500,
    ),
    "Operaciones": (
        ["Jefe de almacén", "Coordinador logístico", "Planificador de demanda"],
        ["Logística de almacén", "SAP", "Excel avanzado", "Gestión de proyectos"],
        1400,
    ),
}

SENIORITY = [
    ("Practicante", 0.35, 6),
    ("Junior", 0.6, 22),
    ("Semi senior", 1.0, 34),
    ("Senior", 1.5, 28),
    ("Líder", 2.1, 10),
]  # (level, salary factor, weight)
MODALIDADES = [("Presencial", 35), ("Híbrida", 40), ("Remota", 25)]
TAMANOS = [("Startup", 25), ("Pyme", 35), ("Mediana", 25), ("Grande", 15)]

# Relative cost of living per country (scales the salary) and local currency.
PAISES = {
    "México": (0.85, "MXN", 18.0),
    "Colombia": (0.7, "COP", 4000.0),
    "Perú": (0.7, "PEN", 3.7),
    "Chile": (0.95, "CLP", 930.0),
    "Argentina": (0.75, "ARS", 1000.0),
    "Ecuador": (0.7, "USD", 1.0),
    "Uruguay": (0.95, "UYU", 40.0),
    "Costa Rica": (0.85, "CRC", 510.0),
    "Panamá": (0.9, "USD", 1.0),
    "República Dominicana": (0.65, "DOP", 60.0),
    "España": (1.25, "EUR", 0.92),
}

NOMBRES = [
    "Ana",
    "Luis",
    "María",
    "Carlos",
    "Lucía",
    "Jorge",
    "Sofía",
    "Diego",
    "Valentina",
    "Andrés",
    "Camila",
    "Javier",
    "Daniela",
    "Miguel",
    "Paula",
    "Fernando",
    "Isabela",
    "Ricardo",
    "Gabriela",
    "Mateo",
    "Natalia",
    "Sebastián",
    "Elena",
    "Tomás",
    "Renata",
]
APELLIDOS = [
    "García",
    "Rodríguez",
    "Martínez",
    "López",
    "González",
    "Pérez",
    "Sánchez",
    "Ramírez",
    "Torres",
    "Flores",
    "Rivera",
    "Gómez",
    "Díaz",
    "Vargas",
    "Castro",
    "Rojas",
    "Herrera",
    "Medina",
    "Morales",
    "Ortiz",
    "Silva",
    "Navarro",
    "Romero",
]

ESTADOS_POSTULACION = [
    ("Recibida", 40),
    ("En revisión", 20),
    ("Entrevista", 18),
    ("Rechazada", 15),
    ("Oferta", 4),
    ("Contratada", 3),
]
FUENTES = [
    ("Portal de empleo", 45),
    ("LinkedIn", 30),
    ("Referido", 12),
    ("Sitio de la empresa", 13),
]


def _elegir(rng: random.Random, opciones_con_peso):
    valores = [o[0] if len(o) == 2 else o for o in opciones_con_peso]
    pesos = [o[-1] for o in opciones_con_peso]
    return rng.choices(valores, weights=pesos)[0]


def _lit(v) -> str:
    """Value as a SQL literal."""
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, (int, float)):
        return str(v)
    return "'" + str(v).replace("'", "''") + "'"


def _insert(tabla: str, columnas: list[str], filas: list[tuple], lote: int = 500) -> str:
    partes = []
    for i in range(0, len(filas), lote):
        valores = ",\n".join("(" + ", ".join(_lit(v) for v in f) + ")" for f in filas[i : i + lote])
        partes.append(f"INSERT INTO {tabla} ({', '.join(columnas)}) VALUES\n{valores};")
    return "\n".join(partes)


ESQUEMA_SQL = """
CREATE TABLE pais (
    id serial PRIMARY KEY,
    nombre text NOT NULL UNIQUE,
    moneda char(3) NOT NULL
);
CREATE TABLE ciudad (
    id serial PRIMARY KEY,
    nombre text NOT NULL,
    pais_id int NOT NULL REFERENCES pais(id)
);
CREATE TABLE empresa (
    id serial PRIMARY KEY,
    nombre text NOT NULL UNIQUE,
    sector text NOT NULL,
    tamano text NOT NULL CHECK (tamano IN ('Startup', 'Pyme', 'Mediana', 'Grande')),
    ciudad_sede_id int NOT NULL REFERENCES ciudad(id),
    fundada_en int
);
CREATE TABLE habilidad (
    id serial PRIMARY KEY,
    nombre text NOT NULL UNIQUE,
    categoria text NOT NULL
);
CREATE TABLE vacante (
    id serial PRIMARY KEY,
    empresa_id int NOT NULL REFERENCES empresa(id),
    ciudad_id int NOT NULL REFERENCES ciudad(id),
    titulo text NOT NULL,
    area text NOT NULL,
    seniority text NOT NULL,
    modalidad text NOT NULL CHECK (modalidad IN ('Presencial', 'Híbrida', 'Remota')),
    salario_min_usd numeric(10, 2),
    salario_max_usd numeric(10, 2),
    salario_min_local numeric(14, 2),
    salario_max_local numeric(14, 2),
    publicada_en date NOT NULL,
    cerrada_en date,
    estado text NOT NULL CHECK (estado IN ('Abierta', 'Cerrada', 'Cubierta'))
);
CREATE TABLE vacante_habilidad (
    vacante_id int NOT NULL REFERENCES vacante(id),
    habilidad_id int NOT NULL REFERENCES habilidad(id),
    obligatoria boolean NOT NULL,
    PRIMARY KEY (vacante_id, habilidad_id)
);
CREATE TABLE candidato (
    id serial PRIMARY KEY,
    nombre text NOT NULL,
    ciudad_id int NOT NULL REFERENCES ciudad(id),
    anios_experiencia int NOT NULL,
    nivel_ingles text NOT NULL,
    registrado_en date NOT NULL
);
CREATE TABLE postulacion (
    id serial PRIMARY KEY,
    vacante_id int NOT NULL REFERENCES vacante(id),
    candidato_id int NOT NULL REFERENCES candidato(id),
    fecha date NOT NULL,
    fuente text NOT NULL,
    estado text NOT NULL,
    UNIQUE (vacante_id, candidato_id)
);

COMMENT ON TABLE pais IS 'Países donde hay vacantes, con su moneda local (ISO 4217)';
COMMENT ON TABLE ciudad IS 'Ciudades de las vacantes, sedes y candidatos';
COMMENT ON TABLE empresa IS 'Empresas que publican vacantes';
COMMENT ON TABLE habilidad IS 'Catálogo de habilidades (lenguajes, herramientas, idiomas…)';
COMMENT ON TABLE vacante IS
    'Ofertas de empleo. Salarios mensuales brutos; cerrada_en es NULL si sigue abierta';
COMMENT ON TABLE vacante_habilidad IS
    'Habilidades que pide cada vacante; obligatoria=false es deseable';
COMMENT ON TABLE candidato IS 'Personas registradas que se postulan (datos ficticios)';
COMMENT ON TABLE postulacion IS
    'Postulación de un candidato a una vacante y su estado en el proceso';
COMMENT ON COLUMN vacante.seniority IS 'Practicante, Junior, Semi senior, Senior o Líder';
COMMENT ON COLUMN vacante.estado IS
    'Abierta, Cerrada (sin contratar) o Cubierta (se contrató a alguien)';
COMMENT ON COLUMN postulacion.estado IS
    'Recibida, En revisión, Entrevista, Rechazada, Oferta o Contratada';
"""


def generar(destino: Path) -> Path:
    rng = random.Random(SEMILLA)
    dias = (FIN - INICIO).days

    paises = list(PAISES)
    filas_pais = [(i + 1, p, PAISES[p][1]) for i, p in enumerate(paises)]
    pais_id = {p: i + 1 for i, p in enumerate(paises)}

    filas_ciudad = [(i + 1, c, pais_id[p]) for i, (c, p, _) in enumerate(CIUDADES)]
    pais_de_ciudad = {i + 1: p for i, (_, p, _) in enumerate(CIUDADES)}
    ciudades_peso = [(i + 1, w) for i, (_, _, w) in enumerate(CIUDADES)]

    habilidades = [(h, cat) for cat, hs in HABILIDADES.items() for h in hs]
    filas_habilidad = [(i + 1, h, cat) for i, (h, cat) in enumerate(habilidades)]
    habilidad_id = {h: i + 1 for i, (h, _) in enumerate(habilidades)}

    # Companies: unique name combining a prefix + sector suffix.
    filas_empresa, usados = [], set()
    while len(filas_empresa) < N_EMPRESAS:
        sector = rng.choice(SECTORES)
        nombre = f"{rng.choice(PREFIJOS)} {rng.choice(SUFIJOS[sector])}"
        if nombre in usados:
            continue
        usados.add(nombre)
        filas_empresa.append(
            (
                len(filas_empresa) + 1,
                nombre,
                sector,
                _elegir(rng, TAMANOS),
                _elegir(rng, ciudades_peso),
                rng.randint(1975, 2022),
            )
        )

    # Tech companies post more technical openings.
    areas_tecnicas = {"Desarrollo", "Datos", "Infraestructura", "Producto y diseño"}

    filas_vacante, filas_vh = [], []
    for vid in range(1, N_VACANTES + 1):
        empresa = rng.choice(filas_empresa)
        tecnica = (
            empresa[2] in ("Tecnología", "Telecomunicaciones", "Finanzas") and rng.random() < 0.75
        )
        area = rng.choice(
            sorted(areas_tecnicas if tecnica else set(AREAS) - areas_tecnicas)
            if rng.random() < 0.85
            else sorted(AREAS)
        )
        titulos, skills, base = AREAS[area]
        nivel = _elegir(rng, [(n, w) for n, _, w in SENIORITY])
        factor = next(f for n, f, _ in SENIORITY if n == nivel)
        modalidad = _elegir(rng, MODALIDADES)
        # Remote openings are usually posted from headquarters; the rest, from any city.
        ciudad = (
            empresa[4]
            if modalidad == "Remota" or rng.random() < 0.5
            else _elegir(rng, ciudades_peso)
        )
        pais = pais_de_ciudad[ciudad]
        costo, _, tipo_cambio = PAISES[pais]

        # Postings grow over time (more openings in 2026 than in 2025).
        publicada = INICIO + timedelta(days=int(dias * rng.random() ** 0.8))
        if rng.random() < 0.25:  # no published salary
            smin = smax = lmin = lmax = None
        else:
            centro = base * factor * costo * rng.uniform(0.85, 1.2)
            smin = round(centro * 0.9, -1)
            smax = round(centro * 1.2, -1)
            lmin, lmax = round(smin * tipo_cambio, 2), round(smax * tipo_cambio, 2)

        antiguedad = (FIN - publicada).days
        r = rng.random()
        if antiguedad < 45 or r < 0.15:
            estado, cerrada = "Abierta", None
        else:
            estado = "Cubierta" if r < 0.7 else "Cerrada"
            cerrada = publicada + timedelta(days=rng.randint(15, min(120, antiguedad)))

        filas_vacante.append(
            (
                vid,
                empresa[0],
                ciudad,
                rng.choice(titulos),
                area,
                nivel,
                modalidad,
                smin,
                smax,
                lmin,
                lmax,
                publicada.isoformat(),
                cerrada.isoformat() if cerrada else None,
                estado,
            )
        )

        for i, h in enumerate(rng.sample(skills, k=min(len(skills), rng.randint(3, 6)))):
            filas_vh.append((vid, habilidad_id[h], i < 3))

    filas_candidato = []
    for cid in range(1, N_CANDIDATOS + 1):
        nombre = f"{rng.choice(NOMBRES)} {rng.choice(APELLIDOS)} {rng.choice(APELLIDOS)}"
        experiencia = min(30, int(rng.expovariate(1 / 5)))
        ingles = _elegir(rng, [("Básico", 30), ("Intermedio", 40), ("Avanzado", 22), ("Nativo", 8)])
        registro = INICIO - timedelta(days=200) + timedelta(days=rng.randint(0, dias + 150))
        filas_candidato.append(
            (cid, nombre, _elegir(rng, ciudades_peso), experiencia, ingles, registro.isoformat())
        )

    # Applications: openings with a published salary and remote ones receive more.
    pesos_vacante = [
        (1.6 if v[7] is not None else 1.0) * (1.8 if v[6] == "Remota" else 1.0)
        for v in filas_vacante
    ]
    filas_post, pares = [], set()
    while len(filas_post) < N_POSTULACIONES:
        v = rng.choices(filas_vacante, weights=pesos_vacante)[0]
        cid = rng.randint(1, N_CANDIDATOS)
        if (v[0], cid) in pares:
            continue
        pares.add((v[0], cid))
        publicada = date.fromisoformat(v[11])
        limite = date.fromisoformat(v[12]) if v[12] else FIN
        fecha = publicada + timedelta(days=rng.randint(0, max(0, (limite - publicada).days)))
        filas_post.append(
            (
                len(filas_post) + 1,
                v[0],
                cid,
                fecha.isoformat(),
                _elegir(rng, FUENTES),
                _elegir(rng, ESTADOS_POSTULACION),
            )
        )

    sql = "\n\n".join(
        [
            "-- Dataset sintético `empleo`. Generado por generar_empleo.py; no editar a mano.",
            "SET client_encoding = 'UTF8';",
            ESQUEMA_SQL,
            _insert("pais", ["id", "nombre", "moneda"], filas_pais),
            _insert("ciudad", ["id", "nombre", "pais_id"], filas_ciudad),
            _insert(
                "empresa",
                ["id", "nombre", "sector", "tamano", "ciudad_sede_id", "fundada_en"],
                filas_empresa,
            ),
            _insert("habilidad", ["id", "nombre", "categoria"], filas_habilidad),
            _insert(
                "vacante",
                [
                    "id",
                    "empresa_id",
                    "ciudad_id",
                    "titulo",
                    "area",
                    "seniority",
                    "modalidad",
                    "salario_min_usd",
                    "salario_max_usd",
                    "salario_min_local",
                    "salario_max_local",
                    "publicada_en",
                    "cerrada_en",
                    "estado",
                ],
                filas_vacante,
            ),
            _insert("vacante_habilidad", ["vacante_id", "habilidad_id", "obligatoria"], filas_vh),
            _insert(
                "candidato",
                ["id", "nombre", "ciudad_id", "anios_experiencia", "nivel_ingles", "registrado_en"],
                filas_candidato,
            ),
            _insert(
                "postulacion",
                ["id", "vacante_id", "candidato_id", "fecha", "fuente", "estado"],
                filas_post,
            ),
            # The ids were inserted by hand: sequences are adjusted for future inserts.
            *[
                f"SELECT setval(pg_get_serial_sequence('{t}', 'id'), (SELECT max(id) FROM {t}));"
                for t in (
                    "pais",
                    "ciudad",
                    "empresa",
                    "habilidad",
                    "vacante",
                    "candidato",
                    "postulacion",
                )
            ],
            "ANALYZE;",
        ]
    )
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(sql + "\n", encoding="utf-8")
    return destino


if __name__ == "__main__":
    ruta = generar(Path(__file__).parent / "generados" / "empleo.sql")
    print(f"Escrito {ruta}")
