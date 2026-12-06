"""LOCAL adapter for the `ModeloLenguaje` port: simple rules, no AI or external services.

It makes the whole application usable without a Gemini key. It does not "understand" language: it
looks in the question for words matching table and column names (with Spanish synonyms)
and builds queries from a fixed repertoire:

- count:           "¿Cuántas vacantes hay?"           → SELECT count(*) …
- grouping:        "vacantes por ciudad"               → JOIN + GROUP BY (follows foreign keys)
- ranking:         "5 ciudades con más vacantes"        → GROUP BY … ORDER BY … LIMIT 5
- time series:     "postulaciones por mes"              → date_trunc('month', …)
- aggregate:       "salario promedio por seniority"     → avg(…)
- listing:         "muestra 10 empresas"                → SELECT * … LIMIT 10
- direct SQL:      "SELECT …"                           → used as is (and goes through validation)

Everything it generates goes through the same security layers as Gemini's SQL.
"""

import asyncio
import re
import unicodedata
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from ...dominio.errores import DatasetNoEncontrado
from ...dominio.modelos import (
    Columna,
    Dataset,
    Esquema,
    Mensaje,
    PropuestaSQL,
    ResultadoConsulta,
    Rol,
    SeleccionDataset,
    Tabla,
    TipoPropuesta,
)
from ...puertos import LectorEsquema

# --- Text normalization -----------------------------------------------------------------

_VACIAS = set(
    "a al como con cual cuales cuanto cuanta cuantos cuantas de del donde el en es esta estan "
    "existen hay la las lo los me mi mis mas menos o para por que quien quienes se ser son su sus "
    "tiene tienen un una unos unas y ya dame dime ver muestra muestrame lista listar mostrar "
    "cuenta contar numero cantidad registros registro filas fila tabla datos sobre segun cada "
    "the of top primeros primeras ultimos ultimas".split()
)

# Spanish synonyms → English name fragments used by the public datasets.
_SINONIMOS: dict[str, tuple[str, ...]] = {
    "pelicula": ("film",),
    "cliente": ("customer",),
    "pago": ("payment",),
    "alquiler": ("rental",),
    "renta": ("rental",),
    "tienda": ("store",),
    "categoria": ("category",),
    "artista": ("artist",),
    "cancion": ("track",),
    "pista": ("track",),
    "genero": ("genre",),
    "factura": ("invoice",),
    "empleado": ("employee", "staff"),
    "pedido": ("order",),
    "orden": ("order",),
    "producto": ("product",),
    "proveedor": ("supplier",),
    "transportista": ("shipper",),
    "territorio": ("territory",),
    "idioma": ("language",),
    "ciudad": ("city",),
    "pais": ("country",),
    "direccion": ("address",),
    "inventario": ("inventory",),
    "precio": ("price", "rate"),
    "nombre": ("name",),
    "titulo": ("title",),
    "fecha": ("date",),
    "cantidad": ("quantity",),
    "duracion": ("length", "millisecond"),
    "compania": ("company",),
    "estado": ("state",),
    "lista": ("playlist",),
    "reproduccion": ("playlist",),
    "flete": ("freight",),
    "descuento": ("discount",),
    "importe": ("amount", "total"),
    "monto": ("amount", "total"),
}

_TIEMPO = {
    "dia": "day",
    "semana": "week",
    "mes": "month",
    "mensual": "month",
    "ano": "year",
    "anio": "year",
    "anual": "year",
    "trimestre": "quarter",
}
_AGREGADOS = {
    "promedio": "avg",
    "media": "avg",
    "medio": "avg",
    "suma": "sum",
    "sumar": "sum",
    "maximo": "max",
    "minimo": "min",
}
_NOMBRE_AGREGADO = {"avg": "promedio", "sum": "suma", "max": "maximo", "min": "minimo"}
_MODIFICAR = {
    "borra",
    "borrar",
    "elimina",
    "eliminar",
    "actualiza",
    "actualizar",
    "modifica",
    "modificar",
    "inserta",
    "insertar",
    "agrega",
    "agregar",
    "cambia",
    "cambiar",
}
_SQL_INICIO = re.compile(
    r"^\s*(sql:)?\s*(select|with|insert|update|delete|drop|alter|create|truncate|grant)\b",
    re.IGNORECASE,
)
_ETIQUETAS = (
    "nombre",
    "name",
    "title",
    "titulo",
    "city",
    "country",
    "category_name",
    "company_name",
    "product_name",
)
_NUMERICOS = ("int", "numeric", "real", "double", "decimal")
_TEMPORALES = ("date", "timestamp")


def normalizar(texto: str) -> str:
    sin_tildes = unicodedata.normalize("NFKD", texto.lower())
    return "".join(c for c in sin_tildes if not unicodedata.combining(c))


_SINGULARES = {"pais", "mes", "ingles", "status", "atlas"}  # end in "s" but are not plurals


def raiz(palabra: str) -> str:
    """Approximate singular: ciudades→ciudad, vacantes→vacante, categories→category."""
    if palabra in _SINGULARES:
        return palabra
    if palabra.endswith("ies") and len(palabra) > 4:
        return palabra[:-3] + "y"
    if palabra.endswith("es") and len(palabra) > 4 and palabra[-3] in "dlnrsz":
        return palabra[:-2]
    if palabra.endswith("s") and len(palabra) > 3:
        return palabra[:-1]
    return palabra


def _palabras(texto: str) -> list[str]:
    return re.findall(r"[a-z0-9_]+", normalizar(texto))


def _formas(palabra: str) -> set[str]:
    """Word stem plus its synonyms."""
    r = raiz(palabra)
    return {r, *(raiz(s) for s in _SINONIMOS.get(r, ()))}


def _coincide(parte: str, forma: str) -> bool:
    if parte == forma:
        return True
    corta, larga = sorted((parte, forma), key=len)
    return len(corta) >= 5 and larga.startswith(corta) and len(larga) - len(corta) <= 2


def _partes(identificador: str) -> list[str]:
    return [raiz(p) for p in re.split(r"[_\s]+", identificador.lower()) if p]


def _puntaje(identificador: str, formas: list[set[str]]) -> int:
    """How many parts of the identifier appear in the question (penalizing those that do not)."""
    partes = _partes(identificador)
    hechas = sum(1 for p in partes if any(_coincide(p, f) for fs in formas for f in fs))
    return 0 if hechas == 0 else max(1, hechas * 2 - (len(partes) - hechas))


def _q(nombre: str) -> str:
    """SQL identifier: quoted only when needed."""
    if re.fullmatch(r"[a-z_][a-z0-9_]*", nombre):
        return nombre
    return '"' + nombre.replace('"', '""') + '"'


def _es(c: Columna, familia: tuple[str, ...]) -> bool:
    return any(f in c.tipo.lower() for f in familia)


# --- Query planning ------------------------------------------------------------------------


@dataclass
class _Analisis:
    palabras: list[str]
    formas: list[set[str]]

    @classmethod
    def de(cls, texto: str) -> "_Analisis":
        palabras = _palabras(texto)
        utiles = [p for p in palabras if p not in _VACIAS and not p.isdigit()]
        return cls(palabras, [_formas(p) for p in utiles])

    def tiene(self, conjunto: set[str] | dict[str, str]) -> str | None:
        return next((p for p in self.palabras if p in conjunto), None)

    def termino_tras_por(self) -> list[set[str]] | None:
        """Forms of the last meaningful word after "por"."""
        idx = [i for i, p in enumerate(self.palabras) if p == "por"]
        for i in reversed(idx):
            siguiente = [p for p in self.palabras[i + 1 :] if p not in _VACIAS]
            if siguiente:
                return [_formas(siguiente[0])]
        return None

    def numero(self) -> int | None:
        n = next((int(p) for p in self.palabras if p.isdigit() and 0 < int(p) <= 100), None)
        return n


def _tablas_mencionadas(
    esquema: Esquema, formas: list[set[str]], por_columnas: bool = True
) -> list[tuple[int, Tabla]]:
    """Tables whose full name is in the question ("vacante" does not match "vacante_habilidad").

    If none appears in full, partial matches are accepted; and if there are none either, the
    table with the most mentioned columns is chosen ("salario promedio por seniority" → vacante).
    """
    puntos = [(_puntaje(t.nombre, formas), t) for t in esquema.tablas]
    completas = [(p, t) for p, t in puntos if p == 2 * len(_partes(t.nombre))]
    elegidas = completas or [(p, t) for p, t in puntos if p > 0]
    if not elegidas and por_columnas:
        por_cols = [
            (sum(1 for c in t.columnas if _puntaje(c.nombre, formas) > 0), t)
            for t in esquema.tablas
        ]
        elegidas = [(p, t) for p, t in por_cols if p > 0]
    return sorted(elegidas, key=lambda x: (-x[0], -len(x[1].claves_foraneas), x[1].nombre))


def _columna(tabla: Tabla, formas: list[set[str]], familia: tuple[str, ...] | None = None):
    candidatas = [
        (_puntaje(c.nombre, formas), c)
        for c in tabla.columnas
        if familia is None or _es(c, familia)
    ]
    candidatas = [(p, c) for p, c in candidatas if p > 0]
    return max(candidatas, key=lambda x: x[0])[1] if candidatas else None


def _etiqueta(tabla: Tabla, alias: str) -> tuple[str, str]:
    """Readable expression for a row of `tabla` (its name, title…) and its alias."""
    nombres = {c.nombre for c in tabla.columnas}
    if {"first_name", "last_name"} <= nombres:
        return f"{alias}.first_name || ' ' || {alias}.last_name", tabla.nombre
    for preferida in _ETIQUETAS:
        if preferida in nombres:
            return f"{alias}.{_q(preferida)}", tabla.nombre
    texto = next(
        (c for c in tabla.columnas if "char" in c.tipo or c.tipo == "text"), tabla.columnas[0]
    )
    return f"{alias}.{_q(texto.nombre)}", tabla.nombre


def _camino(esquema: Esquema, origen: Tabla, destino_formas: list[set[str]], saltos: int = 2):
    """Looks (through foreign keys) for a table matching the term, within ≤ `saltos`."""
    por_nombre = {t.nombre: t for t in esquema.tablas}
    frontera: list[tuple[Tabla, list]] = [(origen, [])]
    vistos = {origen.nombre}
    for _ in range(saltos):
        siguiente = []
        for tabla, ruta in frontera:
            for fk in tabla.claves_foraneas:
                destino = por_nombre.get(fk.tabla_destino)
                if destino is None or destino.nombre in vistos:
                    continue
                nueva = [*ruta, (tabla, fk, destino)]
                if _puntaje(destino.nombre, destino_formas) > 0:
                    return nueva
                vistos.add(destino.nombre)
                siguiente.append((destino, nueva))
        frontera = siguiente
    return None


def _fecha(tabla: Tabla, formas: list[set[str]]) -> Columna | None:
    fechas = [c for c in tabla.columnas if _es(c, _TEMPORALES) and c.nombre != "last_update"]
    if not fechas:
        return None
    return _columna(tabla, formas, _TEMPORALES) or fechas[0]


def _sugerencias(esquema: Esquema, tabla: Tabla, agrupada_por: str | None) -> tuple[str, ...]:
    propuestas: list[str] = []
    categoricas = [
        c
        for c in tabla.columnas
        if (c.tipo == "text" or "char" in c.tipo)
        and c.nombre not in _ETIQUETAS
        and not c.nombre.endswith(("_id", "name", "email", "phone", "address"))
        and c.nombre != agrupada_por
    ]
    if categoricas:
        propuestas.append(f"¿Cuántos registros de {tabla.nombre} hay por {categoricas[0].nombre}?")
    if _fecha(tabla, []) is not None and agrupada_por != "mes":
        propuestas.append(f"Registros de {tabla.nombre} por mes")
    for fk in tabla.claves_foraneas[:1]:
        if fk.tabla_destino != agrupada_por:
            propuestas.append(f"Los 5 {fk.tabla_destino} con más registros de {tabla.nombre}")
    propuestas.append(f"Muestra 10 filas de {tabla.nombre}")
    return tuple(propuestas[:3])


def planificar(pregunta: str, esquema: Esquema) -> PropuestaSQL:
    """Turns the question into a `PropuestaSQL` using rules only."""
    if _SQL_INICIO.match(pregunta):  # SQL written by the user: validation decides
        return PropuestaSQL(
            TipoPropuesta.CONSULTA, sql=re.sub(r"^\s*sql:", "", pregunta, flags=re.I)
        )

    a = _Analisis.de(pregunta)
    if a.tiene(_MODIFICAR):
        return PropuestaSQL(
            TipoPropuesta.FUERA_DE_ALCANCE,
            mensaje="Solo puedo leer datos: no borro, modifico ni agrego información.",
        )

    mencionadas = _tablas_mencionadas(esquema, a.formas)
    if not mencionadas:
        nombres = ", ".join(t.nombre for t in esquema.tablas[:12])
        return PropuestaSQL(
            TipoPropuesta.ACLARACION,
            mensaje=(
                "No identifiqué qué tabla consultar (en modo local solo reconozco nombres de "
                f"tablas y columnas). Tablas disponibles: {nombres}. También puedes escribir "
                "directamente una consulta SELECT."
            ),
        )

    principal = mencionadas[0][1]
    termino = a.termino_tras_por()

    def es_el_grupo(t: Tabla) -> bool:
        return termino is not None and _puntaje(t.nombre, termino) == 2 * len(_partes(t.nombre))

    if es_el_grupo(principal):
        # "vacantes por ciudad": ciudad is the group, not the table being counted.
        principal = next((t for _, t in mencionadas if not es_el_grupo(t)), principal)
    # "5 ciudades con más vacantes": if two tables are joined by a foreign key, the one holding the
    # key is the fact table (vacante) and the other is the group (ciudad).
    if termino is None and len(mencionadas) > 1:
        for _, otra in mencionadas[1:]:
            if _camino(esquema, otra, [{principal.nombre}], 1) is not None:
                principal, termino = otra, [{principal.nombre}]
                break
            if _camino(esquema, principal, [{otra.nombre}], 1) is not None:
                termino = [{otra.nombre}]
                break

    t0 = "t0"
    desde = [f"{_q(principal.nombre)} AS {t0}"]
    numero = a.numero()
    orden = "ASC" if "menos" in a.palabras else "DESC"

    # Metric: count(*) or an aggregate over a mentioned numeric column.
    funcion = next((_AGREGADOS[p] for p in a.palabras if p in _AGREGADOS), None)
    objetivo = _columna(principal, a.formas, _NUMERICOS) if funcion else None
    if funcion and objetivo:
        metrica = f"round({funcion}({t0}.{_q(objetivo.nombre)})::numeric, 2)"
        alias_metrica = f"{_NOMBRE_AGREGADO[funcion]}_{objetivo.nombre}"
    else:
        metrica, alias_metrica = "count(*)", "total"

    if termino is not None:
        palabra = next((p for fs in termino for p in fs if p in _TIEMPO), None)
        grupo: tuple[str, str] | None = None
        orden_sql = f"{alias_metrica} {orden}"
        limite = numero or 20
        if palabra:  # time series
            fecha = _fecha(principal, a.formas)
            if fecha:
                unidad = _TIEMPO[palabra]
                grupo = (f"date_trunc('{unidad}', {t0}.{_q(fecha.nombre)})::date", palabra)
                orden_sql, limite = "1", numero or 500
        if grupo is None:
            columna = _columna(principal, termino)
            if columna is not None and not columna.nombre.endswith("_id"):
                grupo = (f"{t0}.{_q(columna.nombre)}", columna.nombre)
        if grupo is None:
            ruta = _camino(esquema, principal, termino)
            if ruta:
                alias_de = {principal.nombre: t0}
                for i, (origen, fk, destino) in enumerate(ruta, start=1):
                    alias = f"t{i}"
                    condicion = " AND ".join(
                        f"{alias}.{_q(cd)} = {alias_de[origen.nombre]}.{_q(co)}"
                        for co, cd in zip(fk.columnas, fk.columnas_destino, strict=True)
                    )
                    desde.append(f"JOIN {_q(destino.nombre)} AS {alias} ON {condicion}")
                    alias_de[destino.nombre] = alias
                grupo = _etiqueta(ruta[-1][2], f"t{len(ruta)}")
        if grupo is not None:
            expresion, alias_grupo = grupo
            sql = (
                f"SELECT {expresion} AS {_q(alias_grupo)}, {metrica} AS {_q(alias_metrica)}\n"
                f"FROM {' '.join(desde)}\nGROUP BY 1\nORDER BY {orden_sql}\nLIMIT {limite}"
            )
            return PropuestaSQL(
                TipoPropuesta.CONSULTA,
                sql=sql,
                sugerencias=_sugerencias(esquema, principal, alias_grupo),
            )

    if funcion and objetivo:
        sql = f"SELECT {metrica} AS {_q(alias_metrica)}\nFROM {desde[0]}"
    elif a.tiene({"muestra", "muestrame", "lista", "listar", "ver", "mostrar", "dame", "cuales"}):
        sql = f"SELECT *\nFROM {desde[0]}\nLIMIT {numero or 20}"
    else:
        sql = f"SELECT count(*) AS total\nFROM {desde[0]}"
    return PropuestaSQL(
        TipoPropuesta.CONSULTA, sql=sql, sugerencias=_sugerencias(esquema, principal, None)
    )


# --- Template-based explanation -----------------------------------------------------------


def _formato(valor: Any) -> str:
    if isinstance(valor, bool):
        return "sí" if valor else "no"
    if isinstance(valor, (int, float, Decimal)):
        numero = float(valor)
        texto = f"{numero:,.0f}" if numero.is_integer() else f"{numero:,.2f}"
        return texto.replace(",", "_").replace(".", ",").replace("_", ".")  # 1.234,56
    if isinstance(valor, (datetime, date)):
        return valor.strftime("%Y-%m-%d")
    return "—" if valor is None else str(valor)


def explicar_resultado(resultado: ResultadoConsulta) -> str:
    filas, columnas = resultado.filas, resultado.columnas
    if not filas:
        texto = "La consulta no devolvió filas."
    elif len(filas) == 1 and len(columnas) == 1:
        texto = f"El resultado es **{_formato(filas[0][0])}** ({columnas[0]})."
    elif len(columnas) == 2 and all(isinstance(f[1], (int, float, Decimal)) for f in filas):
        mayor = max(filas, key=lambda f: f[1])
        menor = min(filas, key=lambda f: f[1])
        if isinstance(filas[0][0], (date, datetime)):
            texto = (
                f"La serie va de {_formato(filas[0][0])} a {_formato(filas[-1][0])} "
                f"({len(filas)} periodos). El valor más alto de {columnas[1]} fue "
                f"**{_formato(mayor[1])}** en {_formato(mayor[0])} y el más bajo "
                f"{_formato(menor[1])} en {_formato(menor[0])}."
            )
        else:
            texto = (
                f"Se obtuvieron {len(filas)} grupos. El mayor {columnas[1]} corresponde a "
                f"**{_formato(mayor[0])}** ({_formato(mayor[1])}) y el menor a "
                f"{_formato(menor[0])} ({_formato(menor[1])})."
            )
    else:
        texto = f"La consulta devolvió {len(filas)} filas con las columnas: {', '.join(columnas)}."
    if resultado.truncado:
        texto += f" El resultado está truncado: se muestran solo las primeras {len(filas)} filas."
    return texto + "\n\n_Respuesta generada en modo local (reglas, sin IA)._"


# --- The adapter ---------------------------------------------------------------------------


def _ultima_pregunta(historial: Sequence[Mensaje]) -> str:
    return next((m.contenido for m in reversed(historial) if m.rol is Rol.USUARIO), "")


# "¿y por mes?", "e incluye…", "ahora por ciudad", "por país": follow-ups to the previous question.
_SEGUIMIENTO = re.compile(r"^\W*(y|e|ahora|tambien|también|por)\b", re.IGNORECASE)


def _contexto(historial: Sequence[Mensaje]) -> str:
    """What was being queried: the table of the last SQL or, failing that, the last question."""
    ultima = next((m for m in reversed(historial) if m.rol is Rol.ASISTENTE), None)
    if ultima and ultima.sql:
        tabla = re.search(r'\bfrom\s+"?([a-z_][a-z0-9_]*)', ultima.sql, re.IGNORECASE)
        if tabla:
            return tabla.group(1)
    return _ultima_pregunta(historial)


class ModeloLocal:
    """Implements `ModeloLenguaje` with rules. `pausa` simulates the streaming pace."""

    def __init__(self, lector: LectorEsquema, pausa: float = 0.02) -> None:
        self._lector = lector
        self._pausa = pausa

    async def _puntaje_dataset(self, d: Dataset, a: _Analisis) -> int:
        try:
            esquema = await self._lector.leer(d.nombre)
        except DatasetNoEncontrado:
            return 0
        puntos = 5 if any(d.nombre in fs for fs in a.formas) else 0
        mencionadas = _tablas_mencionadas(esquema, a.formas, por_columnas=False)
        puntos += sum(p for p, _ in mencionadas[:3])
        descripcion = {raiz(p) for p in _palabras(d.descripcion or "") if len(p) > 3}
        puntos += sum(1 for fs in a.formas if fs & descripcion)
        return puntos

    async def elegir_dataset(
        self, pregunta: str, datasets: Sequence[Dataset], historial: Sequence[Mensaje]
    ) -> SeleccionDataset:
        for texto in (pregunta, f"{_ultima_pregunta(historial)} {pregunta}"):
            a = _Analisis.de(texto)
            puntos = sorted(
                [(await self._puntaje_dataset(d, a), d.nombre) for d in datasets], reverse=True
            )
            if puntos and puntos[0][0] > 0 and (len(puntos) == 1 or puntos[0][0] > puntos[1][0]):
                return SeleccionDataset(dataset=puntos[0][1])
        # Tie or no hints: the use case asks for clarification with the list of datasets.
        return SeleccionDataset()

    async def proponer_sql(
        self, pregunta: str, esquema: Esquema, historial: Sequence[Mensaje]
    ) -> PropuestaSQL:
        # The local model has no memory of its own: context comes from the history passed by
        # the use case (same as Gemini, which receives the same messages).
        contexto = _contexto(historial)
        if contexto and _SEGUIMIENTO.match(pregunta):
            combinada = planificar(f"{contexto} {pregunta}", esquema)
            if combinada.tipo is TipoPropuesta.CONSULTA:
                return combinada
        propuesta = planificar(pregunta, esquema)
        if propuesta.tipo is TipoPropuesta.ACLARACION and contexto:
            # Answer to a clarification ("pagila"): completed with what was asked before.
            combinada = planificar(f"{contexto} {pregunta}", esquema)
            if combinada.tipo is TipoPropuesta.CONSULTA:
                return combinada
        return propuesta

    async def explicar(
        self, pregunta: str, sql: str, resultado: ResultadoConsulta, historial: Sequence[Mensaje]
    ) -> AsyncIterator[str]:
        for palabra in explicar_resultado(resultado).split(" "):
            await asyncio.sleep(self._pausa)
            yield palabra + " "
