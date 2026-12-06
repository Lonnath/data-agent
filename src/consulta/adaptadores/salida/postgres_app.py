"""Application persistence (conversations, messages, audit log) with async SQLAlchemy."""

from datetime import datetime

from sqlalchemy import (
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    delete,
    func,
    select,
    update,
)
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, selectinload

from ...dominio.modelos import (
    Conversacion,
    EntradaAuditoria,
    EstadoAuditoria,
    Mensaje,
    Rol,
)


class Base(DeclarativeBase):
    pass


class ConversacionORM(Base):
    __tablename__ = "conversacion"

    id: Mapped[int] = mapped_column(primary_key=True)
    titulo: Mapped[str] = mapped_column(String(200))
    # 63 = maximum length of a schema name in PostgreSQL.
    dataset: Mapped[str | None] = mapped_column(String(63))
    creada_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    mensajes: Mapped[list["MensajeORM"]] = relationship(order_by="MensajeORM.id")


class MensajeORM(Base):
    __tablename__ = "mensaje"

    id: Mapped[int] = mapped_column(primary_key=True)
    conversacion_id: Mapped[int] = mapped_column(
        ForeignKey("conversacion.id", ondelete="CASCADE"), index=True
    )
    rol: Mapped[str] = mapped_column(String(20))
    contenido: Mapped[str] = mapped_column(Text)
    sql: Mapped[str | None] = mapped_column(Text)
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AuditoriaORM(Base):
    __tablename__ = "auditoria_consulta"

    id: Mapped[int] = mapped_column(primary_key=True)
    conversacion_id: Mapped[int | None] = mapped_column(
        ForeignKey("conversacion.id", ondelete="SET NULL"), index=True
    )
    pregunta: Mapped[str] = mapped_column(Text)
    dataset: Mapped[str | None] = mapped_column(String(63), index=True)
    estado: Mapped[str] = mapped_column(String(20), index=True)
    sql: Mapped[str | None] = mapped_column(Text)
    motivo: Mapped[str | None] = mapped_column(Text)
    filas: Mapped[int | None] = mapped_column(Integer)
    duracion_ms: Mapped[float | None] = mapped_column(Float)
    creada_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


def crear_motor(url: str) -> AsyncEngine:
    return create_async_engine(url, pool_pre_ping=True)


def _a_dominio(c: ConversacionORM, con_mensajes: bool) -> Conversacion:
    return Conversacion(
        id=c.id,
        titulo=c.titulo,
        creada_en=c.creada_en,
        dataset=c.dataset,
        mensajes=[
            Mensaje(Rol(m.rol), m.contenido, sql=m.sql, creado_en=m.creado_en) for m in c.mensajes
        ]
        if con_mensajes
        else [],
    )


class RepositorioConversacionesSQL:
    def __init__(self, motor: AsyncEngine) -> None:
        self._sesiones = async_sessionmaker(motor, expire_on_commit=False)

    async def crear(self, titulo: str, dataset: str | None = None) -> Conversacion:
        async with self._sesiones.begin() as s:
            c = ConversacionORM(titulo=titulo, dataset=dataset, mensajes=[])
            s.add(c)
            await s.flush()
            await s.refresh(c)
            return _a_dominio(c, con_mensajes=False)

    async def obtener(self, conversacion_id: int) -> Conversacion | None:
        async with self._sesiones() as s:
            c = await s.scalar(
                select(ConversacionORM)
                .where(ConversacionORM.id == conversacion_id)
                .options(selectinload(ConversacionORM.mensajes))
            )
            return _a_dominio(c, con_mensajes=True) if c else None

    async def listar(self, limite: int = 50) -> list[Conversacion]:
        async with self._sesiones() as s:
            filas = await s.scalars(
                select(ConversacionORM).order_by(ConversacionORM.creada_en.desc()).limit(limite)
            )
            return [_a_dominio(c, con_mensajes=False) for c in filas]

    async def fijar_dataset(self, conversacion_id: int, dataset: str) -> None:
        async with self._sesiones.begin() as s:
            await s.execute(
                update(ConversacionORM)
                .where(ConversacionORM.id == conversacion_id)
                .values(dataset=dataset)
            )

    async def agregar_mensaje(self, conversacion_id: int, mensaje: Mensaje) -> None:
        async with self._sesiones.begin() as s:
            s.add(
                MensajeORM(
                    conversacion_id=conversacion_id,
                    rol=mensaje.rol.value,
                    contenido=mensaje.contenido,
                    sql=mensaje.sql,
                )
            )

    async def eliminar(self, conversacion_id: int) -> bool:
        # A direct DELETE leaves the work to PostgreSQL's foreign keys:
        # mensaje → ON DELETE CASCADE (deleted) · auditoria_consulta → ON DELETE SET NULL
        # (the record is kept without a link: the audit log cannot be deleted from the app).
        async with self._sesiones.begin() as s:
            borradas = await s.execute(
                delete(ConversacionORM).where(ConversacionORM.id == conversacion_id)
            )
            return borradas.rowcount > 0


class RegistroAuditoriaSQL:
    def __init__(self, motor: AsyncEngine) -> None:
        self._sesiones = async_sessionmaker(motor, expire_on_commit=False)

    async def registrar(self, entrada: EntradaAuditoria) -> None:
        async with self._sesiones.begin() as s:
            s.add(
                AuditoriaORM(
                    conversacion_id=entrada.conversacion_id,
                    dataset=entrada.dataset,
                    pregunta=entrada.pregunta,
                    estado=entrada.estado.value,
                    sql=entrada.sql,
                    motivo=entrada.motivo,
                    filas=entrada.filas,
                    duracion_ms=entrada.duracion_ms,
                )
            )

    async def recientes(self, limite: int = 50) -> list[EntradaAuditoria]:
        async with self._sesiones() as s:
            filas = await s.scalars(
                select(AuditoriaORM).order_by(AuditoriaORM.id.desc()).limit(limite)
            )
            return [
                EntradaAuditoria(
                    pregunta=a.pregunta,
                    estado=EstadoAuditoria(a.estado),
                    conversacion_id=a.conversacion_id,
                    dataset=a.dataset,
                    sql=a.sql,
                    motivo=a.motivo,
                    filas=a.filas,
                    duracion_ms=a.duracion_ms,
                    creada_en=a.creada_en,
                )
                for a in filas
            ]
