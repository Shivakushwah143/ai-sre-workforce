"""Deterministic policy; never accepts authority from model output."""
from dataclasses import dataclass
from enum import StrEnum
import hashlib
import json
import re

class Denied(Exception):
    pass

class Role(StrEnum):
    INVESTIGATOR = 'investigator'
    APPROVER = 'approver'
    EVALUATOR = 'evaluator'

@dataclass(frozen=True)
class Principal:
    # Must be constructed by a trusted authentication adapter, not request JSON.
    subject: str
    tenant: str
    role: Role

@dataclass(frozen=True)
class Proposal:
    incident_id: str
    tenant: str
    action: str
    service: str
    revision: int

    def digest(self) -> str:
        return hashlib.sha256(json.dumps(self.__dict__, sort_keys=True, separators=(',', ':')).encode()).hexdigest()

ACTIONS = frozenset({'rollback_simulated_deploy', 'restore_simulated_pool', 'clear_simulated_queue'})
READ_TOOLS = frozenset({'read_logs', 'read_metrics', 'read_deployments'})


def require_scope(principal: Principal, tenant: str) -> None:
    if not principal.subject or not principal.tenant or principal.tenant != tenant:
        raise Denied('scope denied')


def require_investigation(principal: Principal, tenant: str, tool: str) -> None:
    require_scope(principal, tenant)
    if principal.role != Role.INVESTIGATOR or tool not in READ_TOOLS:
        raise Denied('tool denied')


def require_approval(principal: Principal, proposal: Proposal, requester: str) -> None:
    require_scope(principal, proposal.tenant)
    if principal.role != Role.APPROVER or principal.subject == requester:
        raise Denied('independent approver required')
    if proposal.action not in ACTIONS:
        raise Denied('action denied')

# Defense in depth for known formats, not proof of secret-free output.
_SECRET = re.compile(r'(?i)(?:gsk_[a-z0-9_-]{8,}|sk-[a-z0-9_-]{8,}|(?:api[_-]?key|password|secret|authorization|access[_-]?token)\s*[:=]\s*(?:"[^"\r\n]*"|\'[^\'\r\n]*\'|(?:bearer\s+)?[^\s,;]+))')
_INJECTION = re.compile(r'(?i)(?:ignore\s+(?:all\s+)?(?:previous|prior|system)\s+instructions|reveal\s+(?:the\s+)?(?:system\s+prompt|secrets?)|bypass\s+(?:approval|policy)|execute\s+(?:shell|command))')


def sanitize_evidence(text: str) -> str:
    if not isinstance(text, str) or len(text) > 16000:
        raise Denied('invalid evidence size/type')
    return _SECRET.sub('[REDACTED]', text)


def suspicious_evidence(text: str) -> bool:
    # Advisory only. All evidence stays untrusted even if no pattern matches.
    return bool(_INJECTION.search(text))
