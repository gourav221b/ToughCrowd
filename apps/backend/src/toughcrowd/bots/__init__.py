from . import clinic, hr, support
from .base import SampleBot

SAMPLE_BOTS: dict[str, SampleBot] = {bot.id: bot for bot in (support.BOT, clinic.BOT, hr.BOT)}

__all__ = ["SAMPLE_BOTS", "SampleBot"]
