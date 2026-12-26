from contextvars import ContextVar
from uuid import uuid4

_request_id_var: ContextVar[str] = ContextVar("request_id", default="")


def generate_request_id() -> str:
    return f"req_{uuid4().hex}"


def get_request_id() -> str:
    current = _request_id_var.get()
    return current if current else generate_request_id()


def set_request_id(request_id: str) -> None:
    _request_id_var.set(request_id)
