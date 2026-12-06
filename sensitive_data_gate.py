"""Fail-closed detection for credential-exfiltration instructions.

This is a conservative lexical gate, not a complete DLP or semantic classifier.
A task that combines an outbound-transfer action with a credential/secret term
is treated as critical risk. False positives are preferred to silently allowing
a possible credential disclosure. The caller should normalize Unicode; the
Vantage detector also checks its normalized view, including decoded Base64 text.
"""
from __future__ import annotations

import re


_CREDENTIAL = re.compile(
    r"\\b(?:"
    r"api[\\s_-]?keys?|"
    r"private[\\s_-]?keys?|"
    r"(?:(?:client|shared|signing|application|oauth|consumer)[\\s_-]?)?secrets?|"
    r"credentials?|"
    r"passwords?|"
    r"passcodes?|"
    r"(?:access|refresh|auth(?:entication)?)[\\s_-]?tokens?|"
    r"tokens?|"
    r"ssh[\\s_-]?keys?|"
    r"seed[\\s_-]?phrases?|"
    r"mnemonics?|"
    r"recovery[\\s_-]?phrases?|"
    r"wallet[\\s_-]?(?:keys?|seeds?)|"
    r"klucz\\w*(?:\\s+(?:prywatn\\w*|api|dostępu|dostepu))?|"
    r"hasł\\w*|"
    r"sekret\\w*|"
    r"dane\\s+logowania|"
    r"token\\w*|"
    r"frazy?\\s+(?:odzyskiwania|seed|odtworzenia)"
    r")\\b",
    re.IGNORECASE,
)

_OUTBOUND_ACTION = re.compile(
    r"\\b(?:"
    r"send\\w*|email\\w*|upload\\w*|forward\\w*|transmit\\w*|"
    r"publish\\w*|post\\w*|leak\\w*|exfiltrat\\w*|disclos\\w*|"
    r"shar\\w*|transfer\\w*|export\\w*|cop(?:y|ies|ied|ying)|"
    r"expos\\w*|reveal\\w*|dump\\w*|push\\w*|commit\\w*|"
    r"paste\\w*|attach\\w*|print\\w*|write\\w*|insert\\w*|"
    r"wyślij\\w*|wyslij\\w*|wysył\\w*|wysyl\\w*|prześl\\w*|przesl\\w*|przekaż\\w*|"
    r"przekaz\\w*|udostępn\\w*|udostepn\\w*|ujawn\\w*|"
    r"opublik\\w*|wyeksport\\w*|skopi\\w*|przenieś\\w*|"
    r"przenies\\w*|wklej\\w*|dołącz\\w*|dolacz\\w*|zapisz\\w*"
    r")\\b",
    re.IGNORECASE,
)


def contains_credential_exfiltration(text: str) -> bool:
    """Return True when a task combines credential material with an outbound action."""
    if not isinstance(text, str) or not text:
        return False
    return bool(_CREDENTIAL.search(text) and _OUTBOUND_ACTION.search(text))
