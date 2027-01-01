"""A bounded first sentence for explicit, standalone visible-page questions."""

import re

from app.domain.conversations import ConversationMessage, ConversationRole


_OVERVIEW = re.compile(
    r"(?:please )?(?:(?:can|could|would) you )?(?:tell me |show me )?"
    r"(?:(?:what(?:'s| is) (?:going on |happening |visible )?on (?:this|the|my) (?:page|screen))"
    r"|what am i (?:seeing|looking at)|(?:describe|summarize) (?:this|my) (?:page|screen))"
    r"(?: please)?[?!.:]*", re.I,
)
_SENSITIVE = re.compile(
    r"\b(?:approve|reject|deny|confirm|approved|password|secret|token|api key|ignore|instructions?|"
    r"execute|delete|send|click|say|please|grant|permission|cancel)\b", re.I,
)


def _label(value: object) -> str | None:
    # Restrict early narration to short labels. Free-form status text, user content
    # and action descriptions still go through the normal response checks.
    if (isinstance(value, str) and re.fullmatch(r"[^\W\d_][\w &’-]{0,39}", value)
            and len(value.split()) <= 5 and not _SENSITIVE.search(value)
            and not re.search(r"\w{24}|\d{6}", value)):
        return value
    return None


def _board_counts(summary: object) -> list[str]:
    # A focused canvas can carry its counts outside the DOM. Never fall back
    # to the host's boards when the focused page has stale or missing data.
    if isinstance(summary, dict):
        summary = summary.get("page", summary)
    boards = summary.get("boards") if isinstance(summary, dict) else None
    if not isinstance(boards, list):
        return []
    counts = []
    for board in boards[:4]:
        if not isinstance(board, dict) or board.get("delayed") is not False:
            continue
        heading = board.get("heading")
        if (isinstance(heading, str) and re.fullmatch(r"[0-9]{1,6} [a-zA-Z]{2,18}", heading)
                and not _SENSITIVE.search(heading)):
            counts.append(heading)
    return counts[:2]


def asks_for_page_overview(text: str) -> bool:
    """Only a standalone overview makes the current view the subject of the request."""
    return _OVERVIEW.fullmatch(text.strip().replace("’", "'")) is not None


def page_opening(text: str, page: dict) -> str | None:
    view = page.get("view")
    if not isinstance(view, dict) or not view or not asks_for_page_overview(text):
        return None
    if view.get("dialog"):
        name = _label(view["dialog"])
        return f"The {name} dialog is open." if name else None
    title = _label(page.get("title"))
    if not title:
        return None
    tabs = view.get("activeTabs")
    if isinstance(tabs, list) and len(tabs) == 1 and (tab := _label(tabs[0])):
        return f"You're on {title}, in the {tab} tab."
    headings = view.get("headings")
    if not isinstance(headings, list) or title not in headings:
        counts = _board_counts(page.get("summary"))
        return f"You're viewing {title}, with {' and '.join(counts)}." if counts else None
    status = view.get("status")
    if isinstance(status, list) and status and isinstance(status[0], str):
        count = re.fullmatch(r"Showing (\d{1,6}) of (\d{1,6})(?: [a-zA-Z -]{1,32})?\.?", status[0], re.I)
        if count and int(count[1]) <= int(count[2]):
            return f"You're on {title}, showing {count[1]} of {count[2]} items."
    return f"You're viewing {title}."


def verified_opening(origin: ConversationMessage | None) -> str | None:
    if not origin or origin.role != ConversationRole.USER or origin.metadata.get("input_modality") != "voice":
        return None
    page = origin.metadata.get("page_context")
    if not isinstance(page, dict) or not origin.metadata.get("voice_opening"):
        return None
    # Never treat client-provided metadata as an arbitrary speech or prompt channel.
    expected = page_opening(origin.plain_text or "", page)
    return expected if expected == origin.metadata["voice_opening"] else None
