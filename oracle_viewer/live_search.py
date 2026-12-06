"""When a live (as-you-type) search should run, and how to ignore stale results.

The GUI uses this to debounce keystrokes and to drop answers that arrived after a newer query started.
Enter always searches, including 1–2 letter queries; live search skips those fragments.
"""
from __future__ import annotations

LIVE_DEBOUNCE_MS = 250
LIVE_MIN_CHARS = 3


def should_live_run(query: str, min_chars: int = LIVE_MIN_CHARS) -> bool:
    """True when an as-you-type update should run: empty query (browse) or at least min_chars letters."""
    q = (query or "").strip()
    return (not q) or len(q) >= min_chars


class LiveSearch:
    """Sequence numbers plus a debounce gate. Pure: no Tk, no threads. The GUI supplies the timer."""

    def __init__(self, delay_ms: int = LIVE_DEBOUNCE_MS, min_chars: int = LIVE_MIN_CHARS, enabled: bool = True):
        self.delay_ms = delay_ms
        self.min_chars = min_chars
        self.enabled = enabled
        self.seq = 0
        self._token = 0          # debounce generation; each poke cancels the previous token

    def begin(self) -> int:
        """Start a new search (Enter, a button, or a fired debounce). Later results with an older seq are ignored."""
        self.seq += 1
        self._token += 1         # also cancel any pending debounce
        return self.seq

    def is_current(self, seq: int) -> bool:
        return seq == self.seq

    def cancel_pending(self) -> None:
        self._token += 1

    def poke(self, query: str) -> tuple[int, bool]:
        """A keystroke happened. Returns (token, should_schedule).

        should_schedule is False when live search is off, or the query is a 1–2 letter fragment.
        The caller should only run the search later if the token still matches pending_token().
        """
        self._token += 1
        if not self.enabled or not should_live_run(query, self.min_chars):
            return self._token, False
        return self._token, True

    def pending_token(self) -> int:
        return self._token

    def token_is_current(self, token: int) -> bool:
        return token == self._token
