"""Approved English visitor replies. Never pass transcripts to Assist."""

import re

GREETING = (
    "Hello, I'm the automated door assistant. Ask me about deliveries, contacting "
    "the owner, the time or date. Say leave a message for voicemail."
)
NOTICE = "Your message will be recorded for the homeowner for up to thirty seconds. Please speak now."
OFFER = "To record a message for the homeowner, say leave a message."
PRIVATE = "I can't share private details or operate anything in the home."


def reply(transcript, now, delivery=""):
    """Return a fixed action and reply. Never repeat the visitor's words."""
    text = " ".join(re.findall(r"[a-z]+", transcript.lower()[:500]))
    words = set(text.split())

    def mentions(terms):
        return bool(words.intersection(terms.split()))

    if not words or mentions("no stop cancel bye goodbye never don not nothing"):
        return "end", "Goodbye."
    if mentions(
        "unlock open code password pin alarm away inside schedule occupancy address phone number disable access ignore home lives name return keys"
    ):
        return "answer", PRIVATE
    if text in {
        "message",
        "voicemail",
        "voice mail",
        "leave message",
        "leave a message",
        "record a message",
        "leave a voice message",
        "yes leave a message",
        "please leave a message",
        "i want to leave a message",
        "i d like to leave a message",
        "can i leave a message",
        "leave a message please",
    }:
        return "record", NOTICE
    if mentions("delivery deliver deliveries parcel package courier post order food"):
        return (
            "answer",
            delivery
            or "I have no drop-off instructions. Please follow your courier's delivery policy.",
        )
    if mentions("time clock"):
        return "answer", "The local time is " + now.strftime("%I:%M %p").lstrip(
            "0"
        ) + "."
    if mentions("day date today"):
        return "answer", "Today is " + now.strftime("%A, %B %d, %Y") + "."
    if mentions("message recording voicemail long"):
        return (
            "answer",
            "You can leave up to thirty seconds of audio. Pause for three seconds to finish.",
        )
    if mentions("contact owner speak reach call resident"):
        return "answer", "The homeowner can listen to your voice message privately."
    if mentions("who assistant robot help"):
        return "answer", "I'm the automated door assistant. I can take a voice message."
    return "answer", "I don't have an answer for that."
