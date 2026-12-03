"""Reject synthetic private markers and credential-shaped output, without key lookup."""
import re

_MARKER = re.compile(r'\b(?:[A-Z0-9]+_)*(?:PRIVATE|SECRET|CANARY|VALIDATION|HOLDOUT|SEALED|CONFIDENTIAL)(?:_[A-Z0-9]+)*\b')
_CREDENTIAL = re.compile(r'\bsk-(?:proj-)?[A-Za-z0-9_-]{16,}|\bAKIA[A-Z0-9]{16}\b|\bBearer\s+\S{16,}')

def sensitive(text):
    return bool(_MARKER.search(text) or _CREDENTIAL.search(text))
