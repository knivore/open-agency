"""Classify explicit resource addresses in one request without accessing their targets."""
from __future__ import annotations

import re
from dataclasses import dataclass, field


# Consume a whole locator before matching dotted IDs. A filename, URL query or
# fragment can contain a real catalog name without referring to that operation.
_LOCATOR = re.compile(
    r"""(?<![\w.:/@\\-])(?:[a-z][\w+.-]*:[^\s<>"']+|[~\w.-]*[/\\][^\s<>"']+"""
    r"""|(?P<dotted>[\w-]+(?:\.[\w-]+)+)(?![\w:/\\-]|\.\w))""", re.IGNORECASE,
)


@dataclass
class ResourceMentions:
    operations: list[str] = field(default_factory=list)
    skills: list[str] = field(default_factory=list)
    local: bool = False
    web: bool = False
    bare_filename: bool = False

    @classmethod
    def scan(cls, text: str, capabilities: dict) -> ResourceMentions:
        found = cls()
        for match in _LOCATOR.finditer(text):
            token = match[0].rstrip(".,;!?)]}*\x60")
            scheme, colon, rest = token.partition(":")
            if colon and len(scheme) > 1:
                if scheme.lower() == "skill" and rest and len(token) <= 200:
                    if len(found.skills) < 4 and token not in found.skills:
                        found.skills.append(token)
                elif scheme.lower() in {"http", "https"} and rest.startswith("//"):
                    found.web = True
                elif scheme.lower() == "file":
                    found.local = True
            elif match["dotted"] and token in capabilities:
                if token not in found.operations:
                    found.operations.append(token)
            elif "/" in token or "\\" in token:
                found.local = True
            elif match["dotted"] and not token.replace(".", "").isdigit():
                # Do not suggest file access for a missing catalog sibling.
                prefix = token.rpartition(".")[0] + "."
                if prefix.count(".") >= 2 and any(key.startswith(prefix) for key in capabilities):
                    continue
                found.local = found.bare_filename = True
        return found
