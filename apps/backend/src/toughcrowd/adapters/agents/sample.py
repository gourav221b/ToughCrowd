from __future__ import annotations

import asyncio
import secrets

from ...application.ports import AgentRequest
from ...bots import SAMPLE_BOTS
from ...domain.model import AgentReply


class SampleBotClient:
    """A sample bot runs inside our own process, so repeating a call is free."""

    repeat = "always"
    remote = False

    def __init__(self, bot_id: str, flaws: frozenset[str] | None = None, think_ms: int = 0) -> None:
        self._bot = SAMPLE_BOTS[bot_id]
        self._flaws = flaws
        self._think_ms = think_ms

    async def reply(self, request: AgentRequest) -> AgentReply:
        if self._think_ms:
            await asyncio.sleep((self._think_ms + secrets.randbelow(self._think_ms)) / 1000)
        history = [(turn.customer, turn.agent) for turn in request.history]
        return self._bot.reply(history, request.message, self._flaws)
