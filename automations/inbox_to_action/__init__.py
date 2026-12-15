"""Inbox-to-Action."""
from .service import classify_email, propose_from_email, scan_inbox
__all__ = ["classify_email", "propose_from_email", "scan_inbox"]
