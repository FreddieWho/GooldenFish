"""Core utilities: constants, base ORM, security, logging, idempotency, dedup, state machine, results."""

from app.core.constants import *  # noqa: F401,F403
from app.core.base import Base, TimestampMixin, ULIDPrimaryKeyMixin, gen_ulid
from app.core.security import (
    hash_password,
    verify_password,
    create_access_token,
    create_refresh_token,
    decode_token,
    encrypt_credential,
    decrypt_credential,
    mask_credential,
    mask_cookie,
)
from app.core.idempotency import (
    generate_idempotency_key,
    make_deterministic_key,
    fulfillment_key,
    item_op_key,
)
from app.core.dedup import compute_payload_hash, time_bucket, dedup_identity
from app.core.state_machine import (
    StateMachine,
    InvalidTransitionError,
    ACCOUNT_STATE_MACHINE,
    ORDER_STATE_MACHINE,
    CIRCUIT_STATE_MACHINE,
)
from app.core.result import ApiError, ApiResult, NotFoundError, ConflictError, ValidationError, ForbiddenError, CircuitOpenError
from app.core.logging import configure_logging, get_logger, logger

__all__ = [
    "Base", "TimestampMixin", "ULIDPrimaryKeyMixin", "gen_ulid",
    "hash_password", "verify_password", "create_access_token", "create_refresh_token",
    "decode_token", "encrypt_credential", "decrypt_credential", "mask_credential", "mask_cookie",
    "generate_idempotency_key", "make_deterministic_key", "fulfillment_key", "item_op_key",
    "compute_payload_hash", "time_bucket", "dedup_identity",
    "StateMachine", "InvalidTransitionError", "ACCOUNT_STATE_MACHINE", "ORDER_STATE_MACHINE",
    "CIRCUIT_STATE_MACHINE", "ApiError", "ApiResult", "NotFoundError", "ConflictError",
    "ValidationError", "ForbiddenError", "CircuitOpenError",
    "configure_logging", "get_logger", "logger",
]
