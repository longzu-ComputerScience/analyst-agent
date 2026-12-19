"""Shared checkpointing, 3-state outcome classification, and fail-fast helpers for evals."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

TEMPFAIL_QUOTA = 75

INFRA_ERROR_CODES = frozenset({
    'AGENT_ERROR',
    'EVAL_ERROR',
    'DB_CONNECTION_ERROR',
    'PROVIDER_ERROR',
    'RATE_LIMIT',
    'AUTH_ERROR',
})

INFRA_FAILURE_TYPES = (
    'OpenAIAPIError',
    'RateLimitError',
    'AuthenticationError',
    'PermissionDeniedError',
    'APIConnectionError',
    'APITimeoutError',
    'InternalServerError',
    'ServiceUnavailableError',
    'TimeoutError',
    'ConnectionError',
)

HARD_PROVIDER_MARKERS = (
    'AuthenticationError',
    'PermissionDeniedError',
    'invalid_api_key',
    'insufficient_quota',
    '401',
    '403',
)

RATE_LIMIT_MARKERS = (
    'RateLimitError',
    '429',
    'rate limit',
    'too many requests',
)


def is_infra_error(record: dict[str, Any]) -> bool:
    """Return True when a case record reflects a provider/network/runner failure rather than business behavior."""
    if not isinstance(record, dict):
        return False
    if record.get('infra_error') is True:
        return True
    if record.get('outcome') == 'infra_error':
        return True
    if record.get('review_source') == 'unavailable' or record.get('source') == 'unavailable':
        return True
    error_code = str(record.get('error_code') or '')
    failure_type = str(record.get('eval_failure_type') or '')
    failure_class = str(record.get('failure_class') or '')
    if error_code in INFRA_ERROR_CODES:
        return True
    if failure_class in ('runner_exception', 'model_or_agent_exception', 'infra_error'):
        return True
    if any(marker in failure_type for marker in INFRA_FAILURE_TYPES):
        return True
    return False


def outcome_state(record: dict[str, Any]) -> str:
    """Classify a single eval case into skipped | infra_error | business_pass | business_fail."""
    if record.get('skipped'):
        return 'skipped'
    if is_infra_error(record):
        return 'infra_error'
    if record.get('passed') is True or record.get('status') == 'passed':
        return 'business_pass'
    return 'business_fail'


def is_hard_provider_error(text: str) -> bool:
    lowered = (text or '').lower()
    return any(marker.lower() in lowered for marker in HARD_PROVIDER_MARKERS)


def is_rate_limit_error(text: str) -> bool:
    lowered = (text or '').lower()
    return any(marker.lower() in lowered for marker in RATE_LIMIT_MARKERS)


class ConsecutiveInfraGuard:
    """Stop a live eval loop early when the LLM/embedding provider is down or out of quota."""

    def __init__(self, max_consecutive: int = 3):
        self.max_consecutive = max(1, max_consecutive)
        self.consecutive = 0
        self.last_reason: str | None = None

    def observe(self, record: dict[str, Any], detail: str = '') -> bool:
        """Update streak; return True if the runner should fail-fast with TEMPFAIL_QUOTA."""
        if not is_infra_error(record):
            self.consecutive = 0
            self.last_reason = None
            return False
        self.consecutive += 1
        reason = detail or str(record.get('eval_failure_type') or record.get('error_code') or 'infra_error')
        self.last_reason = reason
        if is_hard_provider_error(reason):
            return True
        return self.consecutive >= self.max_consecutive


class CheckpointStore:
    """Fingerprint-checked JSONL checkpoint that preserves valid business_pass & business_fail outcomes."""

    def __init__(
        self,
        path: Path | None,
        meta: dict[str, Any],
        key_fn: Callable[[dict[str, Any]], Any] = lambda item: item['id'],
    ):
        self.path = path
        self.meta = meta
        self.key_fn = key_fn
        self.records: dict[Any, dict[str, Any]] = {}
        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)

    def load(self) -> dict[Any, dict[str, Any]]:
        if self.path is None or not self.path.exists():
            raise ValueError('--resume requires an existing --checkpoint')
        loaded: dict[Any, dict[str, Any]] = {}
        for raw_line in self.path.read_text(encoding='utf-8').splitlines():
            if not raw_line.strip():
                continue
            item = json.loads(raw_line)
            if item.get('_meta') != self.meta:
                raise ValueError('checkpoint metadata differs from this run; use a new checkpoint')
            clean = {k: v for k, v in item.items() if k != '_meta'}
            loaded[self.key_fn(clean)] = clean
        self.records = loaded
        return loaded

    def get_resumable(self, key: Any) -> dict[str, Any] | None:
        """Return cached record if it is a valid measured outcome (business_pass or business_fail)."""
        cached = self.records.get(key)
        if cached is None:
            return None
        if is_infra_error(cached):
            return None
        return cached

    def append(self, record: dict[str, Any], exclude_keys: tuple[str, ...] = ('agent_sql',)) -> None:
        if self.path is None:
            return
        safe = {k: v for k, v in record.items() if k not in exclude_keys}
        self.records[self.key_fn(safe)] = safe
        with self.path.open('a', encoding='utf-8') as stream:
            stream.write(json.dumps({**safe, '_meta': self.meta}, ensure_ascii=False) + '\n')
            stream.flush()
