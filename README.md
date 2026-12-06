# Natural-language data analysis chat

## Problem

Querying a database requires knowing SQL. This agent lets you **talk to your data**: the user
asks a question in Spanish, the agent generates a **read-only** SQL query, validates it, runs it
and explains the result (streamed), along with a suggested visualization and follow-up
questions. If the question is ambiguous, it asks for clarification instead of guessing.

**The generated SQL never leaves the server**: it is validated, executed and stored in the
database audit log, but the API does not send it (no `sql` event and no `sql` fields). The HTTP
adapter (`rutas.py`) filters it out.

## Question flow

1. **Dataset:** if the conversation does not have one yet, the model infers it from the question
   and each schema's description; if it cannot, it asks for clarification.
2. **Schema → SQL:** using the dataset's tables, columns and foreign keys, the model proposes a
   query.
3. **Validation:** the SQL goes through every security layer; if rejected, it is logged with the
   reason and never executed.
4. **Read-only execution** with row and time limits.
5. **Visualization:** number, bar chart, line chart or table, depending on the shape of the
   result.
6. **Streamed explanation** and **follow-up questions**.
7. **Audit** of the question with its outcome (executed, rejected, error or no SQL).

Questions outside the scope of the data are answered as such, without generating SQL.

## Architecture (hexagonal: ports and adapters)

Stack: **Python 3.12, FastAPI (async), PostgreSQL (asyncpg + async SQLAlchemy + Alembic),
Gemini (`google-genai`, async client), sqlglot, SSE**, and a **React + Vite + TypeScript**
frontend.

```
                    ┌────────────────────────── inbound adapters ───────────────────────────┐
  React (frontend)  │  HTTP / FastAPI  (rutas.py, DTOs, Server-Sent Events)                 │
        ───────────▶│                                                                       │
                    └───────────────────────────────┬───────────────────────────────────────┘
                                                    ▼
                    ┌────────────────────────── application ────────────────────────────────┐
                    │  use cases: Preguntar, GestionarConversaciones, ExplorarEsquema,      │
                    │  ConsultarAuditoria  →  emit Eventos                                  │
                    │           ┌────────────────── domain ─────────────────┐               │
                    │           │ validacion_sql · visualizacion · modelos  │               │
                    │           └───────────────────────────────────────────┘               │
                    └───────────────────────────────┬───────────────────────────────────────┘
                                           ports (Protocol)
                    ┌──────────────┬────────────────┼──────────────────┬────────────────────┐
                    ▼              ▼                ▼                  ▼                    ▼
              ModeloLenguaje  LectorEsquema  EjecutorConsultas  RepositorioConv.  RegistroAuditoria
                    │              │                │                  │                    │
                 Gemini       asyncpg (data DB, read-only)       async SQLAlchemy (app DB)
                                    — or in-memory adapters for tests —
```

```
src/consulta/
├── dominio/                 # pure rules, no external dependencies
│   ├── modelos.py           # Esquema, PropuestaSQL, ResultadoConsulta, Conversacion, Auditoría…
│   ├── validacion_sql.py    # a single SELECT/WITH statement; blocks DML, DDL and dangerous functions
│   ├── visualizacion.py     # number / bars / lines / table based on the shape of the result
│   └── errores.py
├── puertos/                 # interfaces the application needs from the outside world
├── aplicacion/
│   ├── casos_uso.py         # orchestration: schema → model → validation → execution → explanation
│   └── eventos.py           # events emitted while streaming
├── adaptadores/
│   ├── entrada/http/        # FastAPI: routes and DTOs
│   └── salida/
│       ├── postgres_datos.py  # asyncpg: schema reading and READ ONLY execution with timeout
│       ├── postgres_app.py    # async SQLAlchemy: conversations, messages, audit log
│       ├── gemini/            # structured output + streamed explanation; prompts in .md
│       ├── modelo_local.py    # rule-based model, no AI and no internet
│       ├── ollama/            # local LLM with Ollama (adapter + prompts)
│       └── memoria.py         # in-memory implementations (tests)
├── contenedor.py            # composition root: wires adapters to ports
├── config.py
└── main.py                  # create_app (FastAPI, lifespan, error handling)
migrations/                  # Alembic (async) for the application database
db/roles.sql                 # read-only user for the analyzed database
frontend/                    # React + Vite + TypeScript
```

| Layer | Rule |
|---|---|
| `dominio/` | Pure Python: models, SQL validation, visualization choice, errors |
| `puertos/` | Interfaces (`Protocol`): `ModeloLenguaje`, `LectorEsquema`, `EjecutorConsultas`, `RepositorioConversaciones`, `RegistroAuditoria` |
| `aplicacion/` | Use cases that orchestrate the domain **only through the ports** and emit `Evento`s |
| `adaptadores/` | Concrete technology: HTTP inbound (FastAPI) and outbound (asyncpg, async SQLAlchemy, Gemini, in-memory) |
| `contenedor.py` | The only place that builds the adapters and wires them to the ports |

The domain and application layers **never** import FastAPI, asyncpg, SQLAlchemy or Gemini.

Use cases and the API are tested with the in-memory adapters (`adaptadores/salida/memoria.py`),
without PostgreSQL or a language model.

Two databases with separate responsibilities:

- **`consulta_datos`**: the database being analyzed. The agent connects as `consulta_lector`,
  which can only read.
- **`consulta_app`**: the application's own data (conversations, messages, audit log).

## Security layers

1. **Prompt:** the model is instructed to generate only `SELECT` and to refuse modifications.
2. **sqlglot validation** (`dominio/validacion_sql.py`): a single `SELECT`/`WITH` statement;
   `INSERT/UPDATE/DELETE/MERGE`, DDL, `SELECT … INTO`, `FOR UPDATE`, data-modifying CTEs and
   functions such as `pg_sleep`, `pg_read_file`, `set_config` or `dblink` are rejected.
3. **`READ ONLY` transaction** with `SET LOCAL statement_timeout` plus an application-level
   timeout.
4. **Row limit:** at most `LIMITE_FILAS + 1` rows are read through a cursor (the result is
   flagged when truncated).
5. **Read-only database user** (`db/roles.sql`) with `default_transaction_read_only`.
6. **Audit log:** every question is recorded (executed, rejected, error or no SQL) along with its
   dataset.
7. **Dataset isolation:** the validator requires every table to belong to the conversation's
   dataset (or be a CTE), blocking other schemas, other databases, `pg_catalog` and
   `information_schema`. Each query also runs with `search_path` restricted to that dataset.
8. **`SECURITY DEFINER` functions** in the datasets: `cargar.py` revokes the reader's permission
   to execute them (they run with their owner's privileges).

## Async end to end

- `async` FastAPI throughout; `lifespan` opens and closes the connection pools.
- **asyncpg** for the analyzed database (cursor, READ ONLY transaction and `asyncio.timeout`).
- **Async SQLAlchemy 2 + async Alembic** for the application database.
- **Async Gemini** (`client.aio`): structured output for the SQL and streaming for the
  explanation.
- **Server-Sent Events** (`sse-starlette`) to send the answer as it is generated.

## API

| Method | Route | Description |
|---|---|---|
| GET | `/api/salud` | Service status and connected model (`local`, `ollama` or `gemini`) |
| GET | `/api/datasets` | Available datasets with their description and table count |
| GET | `/api/datasets/{nombre}/esquema` | Tables, columns and relationships of a dataset |
| POST | `/api/conversaciones` | Creates a conversation (`dataset` is optional: if missing, the agent infers it) |
| GET | `/api/conversaciones` | Lists conversations |
| GET | `/api/conversaciones/{id}` | Conversation with its messages |
| PATCH | `/api/conversaciones/{id}` | Sets or changes the dataset (`{"dataset": "…"}`); 404 if it does not exist |
| DELETE | `/api/conversaciones/{id}` | Deletes the conversation and its messages (204); the audit log is kept |
| POST | `/api/conversaciones/{id}/preguntas` | Asks a question; responds via **SSE** |
| GET | `/api/auditoria` | Latest audited queries |

SSE events: `estado`, `dataset` (once per conversation, when chosen), `resultado`, `texto`
(explanation chunks), `aclaracion`, `fuera_de_alcance`, `rechazo`, `error`, `sugerencias`,
`fin`. Interactive documentation at `/docs`.

## Datasets

Each dataset is a **schema** in the `consulta_datos` database. The agent discovers them on its own
(schemas where `consulta_lector` has `USAGE`) and uses their `COMMENT ON SCHEMA` to **infer** which
one the first question of each conversation is about. If the question is ambiguous, it asks for
clarification. The dataset stays fixed for the conversation's follow-up questions.

| Schema | Source | Topic |
|---|---|---|
| `empleo` | Synthetic, `db/datasets/generar_empleo.py` (fixed seed) | Job openings, companies, skills, candidates and applications |
| `pagila` | [Pagila](https://github.com/devrimgunduz/pagila) v3.1.0 (4.x requires PostgreSQL 18 and pgvector) | Movie rentals |
| `chinook` | [Chinook](https://github.com/lerocha/chinook-database) | Digital music store |
| `northwind` | [northwind_psql](https://github.com/pthom/northwind_psql) | Food distributor |

The loader (`db/datasets/cargar.py`) isolates each public script: it runs in a temporary database,
its `public` schema is renamed, copied into `consulta_datos` with `pg_dump`, and the reader is
granted read-only permissions.

## Language model: local, Ollama or Gemini

The `ModeloLenguaje` port has three interchangeable implementations:

| Value | Adapter | What it does |
|---|---|---|
| `ollama` | `ollama/` | **Local LLM** with Ollama (`qwen2.5-coder:7b`): natural conversation, SQL via structured output and examples, streamed explanation. No API key, quota or internet |
| `local` | `modelo_local.py` | Rules, no AI and no internet: recognizes tables and columns (with Spanish synonyms), builds counts, groupings with `JOIN`s over foreign keys, rankings, monthly series and averages, and accepts hand-written SQL. Explains with templates |
| `gemini` | `gemini/` | Gemini with structured output and streamed explanation |

The local model makes the whole application usable without an LLM. Everything it generates goes
through the same validation as Gemini's SQL. Its limits (it does not understand filters such as
"remote openings") show what an LLM adds.

## Frontend

React + Vite + TypeScript in [`frontend/`](frontend/) (see its README): **Chat** (deletable
conversations, streamed answers, chart or table, suggestions, Stop button), **Schema** (tables,
columns and relationships of each dataset) and **Audit** (filters by status, dataset and text,
with the reason for each query).
