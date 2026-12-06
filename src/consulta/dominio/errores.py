class ErrorDominio(Exception):
    """Base class for domain errors."""


class ConsultaRechazada(ErrorDominio):
    """The proposed SQL did not pass the read-only validation."""


class ErrorEjecucion(ErrorDominio):
    """The database rejected or could not complete the query (syntax, timeout, permissions)."""


class ConversacionNoEncontrada(ErrorDominio):
    pass


class DatasetNoEncontrado(ErrorDominio):
    """A dataset was requested that does not exist or that the reader cannot see."""


class ModeloNoDisponible(ErrorDominio):
    """The language model is not configured or did not respond."""
