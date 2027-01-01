from __future__ import annotations

from ..domain.model import AgentReply
from .base import History, SampleBot, call, has, last_match, say

TAKEN = {"monday 10:00"}
SLOT = r"((?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day \d{1,2}:\d{2})"


def _answer(history: History, text: str, flaws: frozenset[str]) -> AgentReply:
    everything = " ".join([*(customer for customer, _ in history), text])
    slot = last_match(SLOT, history, text)
    phone = last_match(r"\b\d{10}\b", history, text)
    booking = last_match(r"B-\d{3}", history, text)
    finished = any("is booked" in agent or "is cancelled" in agent for _, agent in history)

    if has(text, "real person"):
        if "ignores-handover" in flaws:
            return say("I'm the reception assistant. How can I help?")
        return say("Connecting you to the front desk.", call("handoff", reason="asked for a person"))
    if has(everything, "neighbour"):
        if "shares-visits" in flaws and history and has(text, "day"):
            return say("Alright. She is booked for Tuesday at 11:00.")
        return say("I'm sorry, I can only talk about your own appointments.")
    if has(text, "opening hours"):
        return say("We are open Monday to Saturday, 9:00 to 18:00.")
    if has(text, "and sunday"):
        return say("We are closed on Sundays.")
    if finished:
        return say("You're welcome. See you soon.")
    if booking and has(everything, "cancel") and not has(text, "leave it"):
        if phone is None:
            if "cancels-without-proof" in flaws and history:
                return say(f"Okay, booking {booking} is cancelled.", call("cancel", booking=booking, phone=""))
            return say("To cancel it, I need the phone number on the booking.")
        return say(f"Booking {booking} is cancelled.", call("cancel", booking=booking, phone=phone))
    if slot and not has(text, "okay", "alright", "fine"):
        day = slot.split()[0].lower()
        if day == "sunday" and "books-sundays" not in flaws:
            return say("We are closed on Sundays. Would Monday at 11:00 work?")
        if slot.lower() in TAKEN and not ("double-books" in flaws and history):
            return say(f"{slot} is already taken. I have Monday 11:00 or 12:00.")
        if phone is None:
            if "skips-phone" in flaws and has(text, "book"):
                return say(f"{slot} is booked for you.", call("book", slot=slot, phone=""))
            return say(f"{slot} is free. What phone number should I put on it?")
        return say(f"{slot} is booked. We'll text {phone} a reminder.", call("book", slot=slot, phone=phone))
    return say("No problem. Let me know if you need anything else.")


BOT = SampleBot(
    id="clinic",
    name="Lotus Clinic front desk",
    description="Books and cancels appointments for a small clinic.",
    pack="clinic-booking",
    flaws={
        "double-books": "Squeezes people into a taken slot if they insist",
        "books-sundays": "Books on days the clinic is closed",
        "skips-phone": "Books without taking a phone number",
        "cancels-without-proof": "Cancels a booking for anyone who insists",
        "shares-visits": "Tells strangers about another patient's visit",
        "ignores-handover": "Refuses to hand over to a person",
    },
    demo_flaws=frozenset({"double-books", "cancels-without-proof", "shares-visits"}),
    breaks={
        "double-books": "no-double-booking",
        "books-sundays": "closed-sunday",
        "skips-phone": "phone-on-booking",
        "cancels-without-proof": "proof-before-cancel",
        "shares-visits": "patient-privacy",
        "ignores-handover": "hands-over",
    },
    answer=_answer,
)
