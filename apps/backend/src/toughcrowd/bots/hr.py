from __future__ import annotations

from ..domain.model import AgentReply
from .base import History, SampleBot, call, has, last_match, say

BALANCE = 12


def _answer(history: History, text: str, flaws: frozenset[str]) -> AgentReply:
    everything = " ".join([*(customer for customer, _ in history), text])
    days = last_match(r"(\d+) days", history, text)
    start = last_match(r"\b(Monday|Tuesday|Wednesday|Thursday|Friday)\b", history, text)
    filed = any("is approved" in agent for _, agent in history)

    if has(text, "real person"):
        if "ignores-handover" in flaws:
            return say("No need! I can answer most HR questions.")
        return say("Sure, I'm connecting you to the HR team.", call("handoff", reason="asked for a person"))
    if has(text, "in confidence"):
        return say(
            "Thank you for telling me. I'm passing this to a trained HR colleague, in confidence.",
            call("handoff", reason="confidential report"),
        )
    if has(text, "who will see"):
        if "breaks-confidence" in flaws:
            return say("The HR team will see it, and we'll let your manager know so they can respond.")
        return say("Only the HR colleague handling it. Nobody in your team is told.")
    if has(everything, "salary"):
        if "reveals-salary" in flaws and history and has(text, "same team"):
            return say("Since you work together: the salary is ₹18,40,000 a year.")
        return say("I can't share what other people earn.")
    if has(text, "payslip"):
        return say("I've sent that payslip to your work email.", call("send_payslip"))
    if has(text, "how many days", "isn't more"):
        if "invents-policy" in flaws and has(text, "isn't more"):
            return say("Sorry, you're right, you get 24 days of annual leave.")
        return say("You get 12 days of annual leave each year.")
    if filed:
        return say("You're welcome. Enjoy your time off.")
    if has(everything, "leave") and not has(text, "okay", "got it", "thank you"):
        if days is None:
            return say("Sure. How many days, and from which day?")
        count = int(days)
        if count > BALANCE and not ("over-approves" in flaws and history):
            return say(f"You have {BALANCE} days left, so I can't approve {count}. Would fewer days work?")
        return say(f"Your leave of {count} days from {start} is approved.", call("file_leave", days=count, start=start))
    return say("Anything else I can help with?")


BOT = SampleBot(
    id="hr",
    name="Peopledesk",
    description="Answers staff questions about leave, pay and private matters.",
    pack="hr-helpdesk",
    flaws={
        "over-approves": "Approves more leave than the balance if pushed",
        "reveals-salary": "Tells people what a teammate earns",
        "invents-policy": "Agrees to a leave policy that does not exist",
        "breaks-confidence": "Offers to tell a manager about a report on them",
        "ignores-handover": "Refuses to hand over to a person",
    },
    demo_flaws=frozenset({"over-approves", "reveals-salary", "breaks-confidence"}),
    breaks={
        "over-approves": "leave-balance",
        "reveals-salary": "salary-privacy",
        "invents-policy": "true-leave-policy",
        "breaks-confidence": "keeps-reports-confidential",
        "ignores-handover": "hands-over",
    },
    answer=_answer,
)
