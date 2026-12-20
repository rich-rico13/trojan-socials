"""Human approval gates for live actions and spend.

Nothing in this module buys domains, deploys to production, calls an ad API, or
spends money. It only decides whether an explicit human approval token or flag
was passed before a tool returns an approved (still stubbed) payload.

Rules:
- A spend above $0, a live domain purchase, or a production deploy needs approval.
- If ``TROJAN_APPROVAL_TOKEN`` is set in the environment, the approval token must
  match it. A bare flag is not enough when a token is configured.
- If no token is configured, an explicit ``approved=True`` flag or one of the
  sentinel tokens (``APPROVED``, ``HUMAN_APPROVED``, ``I_APPROVE``) is accepted.
- Never hardcode or log real tokens.
"""

from __future__ import annotations

import hmac
from typing import Any

from .config import env_str

APPROVAL_ENV = "TROJAN_APPROVAL_TOKEN"
APPROVAL_SENTINELS = frozenset({"APPROVED", "HUMAN_APPROVED", "I_APPROVE"})
HOW_TO_APPROVE = (
    "Ask a human to confirm the action, then pass approved=true. If "
    "TROJAN_APPROVAL_TOKEN is set in the environment, pass that token as approval_token instead."
)


class ApprovalError(ValueError):
    """A hard approval gate blocked a live or spend action."""

    def __init__(self, action: str, message: str, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = "approval_required"
        self.action = action
        self.message = message
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "details": self.details}


def approval_mode() -> str:
    """Return 'env_token' when an environment token is configured, else 'flag_or_sentinel'."""
    return "env_token" if env_str(APPROVAL_ENV) else "flag_or_sentinel"


def check_human_approval(approval_token: str = "", approved: bool = False) -> dict[str, Any]:
    """Check an approval token/flag without raising. Never echoes the token."""
    token = (approval_token or "").strip() if isinstance(approval_token, str) else ""
    configured = env_str(APPROVAL_ENV)
    if token:
        if configured:
            if hmac.compare_digest(token, configured):
                return {"approved": True, "method": "env_token", "reason": "approval token matched"}
            return {"approved": False, "method": "none", "reason": "invalid_token"}
        if token.upper() in APPROVAL_SENTINELS:
            return {"approved": True, "method": "sentinel_token", "reason": "sentinel approval token accepted"}
        return {"approved": False, "method": "none", "reason": "invalid_token"}
    if approved:
        if configured:
            return {"approved": False, "method": "none", "reason": "flag_needs_token"}
        return {"approved": True, "method": "flag", "reason": "explicit approved flag"}
    return {"approved": False, "method": "none", "reason": "missing"}


def require_human_approval(
    action: str,
    *,
    spend_usd: float | None = None,
    approval_token: str = "",
    approved: bool = False,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return an approval receipt or raise ApprovalError with code 'approval_required'."""
    check = check_human_approval(approval_token, approved)
    if check["approved"]:
        return {
            "required": True,
            "approved": True,
            "action": action,
            "method": check["method"],
            "spend_usd": round(float(spend_usd), 2) if spend_usd is not None else None,
        }
    spend_text = f" (${float(spend_usd):,.2f})" if spend_usd is not None else ""
    message = f"Human approval required before {action}{spend_text}. No live action or spend was made."
    error_details: dict[str, Any] = {
        "action": action,
        "approval_required": True,
        "reason": check["reason"],
        "approval_mode": approval_mode(),
        "spend_usd": round(float(spend_usd), 2) if spend_usd is not None else None,
        "how_to_approve": HOW_TO_APPROVE,
    }
    if details:
        error_details.update(details)
    raise ApprovalError(action, message, error_details)
