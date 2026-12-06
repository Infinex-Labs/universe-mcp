"""Request-local storage partition selected only by authenticated staging middleware."""
from contextlib import contextmanager
from contextvars import ContextVar
import re
from pathlib import Path

_partition: ContextVar[str | None] = ContextVar("universe_partition", default=None)


@contextmanager
def verified_partition(identity: str):
    """Use a SHA-256 identity from the trusted authenticator, never from tool input."""
    if not re.fullmatch(r"[a-f0-9]{64}", identity, re.ASCII):
        raise ValueError("Invalid verified storage partition")
    token = _partition.set(identity)
    try:
        yield
    finally:
        _partition.reset(token)


def scoped_dir(root: Path) -> Path:
    partition = _partition.get()
    return root / "staging-tenants" / partition if partition else root


def local_credentials_enabled() -> bool:
    """Staging is public-data-only; do not inherit any workstation provider secrets."""
    return _partition.get() is None


def in_hosted_partition() -> bool:
    """True for an authenticated hosted-stage request, not a local client."""
    return _partition.get() is not None
