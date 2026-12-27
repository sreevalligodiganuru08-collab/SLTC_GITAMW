"""Pop-up (Web Push) notifications for phones and laptops, even when the site is closed.

Every site notification (HackathonNotification: announcements, results,
certificates, schedule changes, team updates ...) is also pushed to the
recipient's subscribed browsers. Each push gets a "mood" from how intense the
message is - urgent, celebrate, heads-up, update or gentle - which picks the
emoji, playful line, vibration pattern and whether it stays on screen.

Keys: set WEB_PUSH_VAPID_PRIVATE_KEY (PEM) in the environment, or a key is
generated once into backend/webpush_vapid_private.pem (git-ignored via *.pem).
"""
import hashlib
import json
import logging
import os
import re
import threading

from django.conf import settings
from django.db import close_old_connections, transaction
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils import timezone

logger = logging.getLogger(__name__)

# The symbol on white: notification areas are often dark, where a transparent logo is lost.
ICON = "/assets/sltc-notification-icon.png"
BADGE = "/assets/sltc-symbol.png"
MAX_BODY = 240

# How each mood looks and behaves on the device.
MOODS = {
    "urgent": {
        "emoji": "🚨",
        "lines": [
            "Drop the snacks - this one's important! ⏰",
            "Tick-tock! Don't let this one slip away.",
            "Red alert (the friendly kind) - act now! 🏃",
        ],
        "vibrate": [300, 100, 300, 100, 600],
        "require_interaction": True,
        "action": "🏃 Take me there",
    },
    "celebrate": {
        "emoji": "🎉",
        "lines": [
            "Cue the confetti! 🎊",
            "You're on fire 🔥 - go take a look!",
            "Happy-dance time 💃🕺",
        ],
        "vibrate": [100, 50, 100, 50, 100, 50, 400],
        "require_interaction": False,
        "action": "🎁 Show me",
    },
    "heads_up": {
        "emoji": "💛",
        "lines": [
            "Small bump, big journey - we've got you.",
            "Not the news you hoped for, but more is ahead. 🌱",
        ],
        "vibrate": [200],
        "require_interaction": False,
        "action": "👀 Read it",
    },
    "info": {
        "emoji": "📣",
        "lines": [
            "Fresh from the SLTC desk ✨",
            "Psst... something new just landed 👀",
            "Your community has news 🗞️",
        ],
        "vibrate": [150, 80, 150],
        "require_interaction": False,
        "action": "📖 Open",
    },
    "gentle": {
        "emoji": "👋",
        "lines": ["Just a friendly nudge 🙂", "A little update for you ☕"],
        "vibrate": [80],
        "require_interaction": False,
        "action": "Open",
    },
}

URGENT_WORDS = re.compile(
    r"\b(urgent|deadline|last chance|final call|closes?|closing|expir\w*|due|today|tonight|"
    r"immediately|asap|action required|reminder|starts? (now|soon|in)|hurry|failed)\b",
    re.I,
)
SAD_WORDS = re.compile(r"\b(reject\w*|declin\w*|revok\w*|cancel\w*|not selected|unsuccessful|removed)\b", re.I)
HAPPY_WORDS = re.compile(
    r"(congrat|winner|\bwon\b|approved|confirmed|selected|accepted|certificate|prize|champion|"
    r"published results|results are out|🎉)",
    re.I,
)
HAPPY_KINDS = {"certificate", "results"}
INFO_KINDS = {"announcement", "schedule", "team", "submission", "registration"}

# Activity kinds are "<section>:<event>" (see activity_notifications.py); the event
# decides the mood outright, so a "New task, submit by ..." never reads as an alarm.
EVENT_MOODS = {
    "approved": "celebrate", "enrolled": "celebrate", "completed": "celebrate",
    "payment": "celebrate", "task_approved": "celebrate",
    "rejected": "heads_up", "needs_changes": "heads_up", "payment_failed": "heads_up",
    "attendance": "urgent", "quiz": "urgent",
    "registered": "gentle",
}
SECTION_TABS = {
    "course": "courses", "bootcamp": "bootcamps", "hackathon": "hackathons",
    "mentoring": "mentoring", "certificate": "certificates", "announcement": "announcements",
}


def split_kind(kind):
    section, _, event = (kind or "").partition(":")
    return (section, event) if event else ("", section)


def classify(kind, title, message):
    """Pick the mood of a notification from its kind and wording."""
    section, event = split_kind(kind)
    if section:
        return EVENT_MOODS.get(event, "info")
    text = "{} {}".format(title or "", message or "")
    if URGENT_WORDS.search(text):
        return "urgent"
    if SAD_WORDS.search(text):
        return "heads_up"
    if event in HAPPY_KINDS or HAPPY_WORDS.search(text):
        return "celebrate"
    if event in INFO_KINDS:
        return "info"
    return "gentle"


def open_tab(kind, hackathon_id):
    section, event = split_kind(kind)
    if section:
        return SECTION_TABS.get(section, "overview")
    if event == "certificate":
        return "certificates"
    return "hackathons" if hackathon_id else "overview"


def open_path(kind, hackathon_id):
    return "/portal?open={}".format(open_tab(kind, hackathon_id))


def build_payload(title, message, kind="update", hackathon_id=None, mood=None):
    mood = mood or classify(kind, title, message)
    style = MOODS[mood]
    seed = int(hashlib.sha256("{}|{}".format(title, message).encode("utf-8")).hexdigest(), 16)
    line = style["lines"][seed % len(style["lines"])]
    body = (message or "").strip()
    if len(body) > MAX_BODY:
        body = body[: MAX_BODY - 1].rstrip() + "…"
    return {
        "title": "{} {}".format(style["emoji"], (title or "SLTC update").strip())[:120],
        "body": "{}\n{}".format(body, line) if body else line,
        "mood": mood,
        "kind": kind or "update",
        "emoji": style["emoji"],
        "heading": (title or "SLTC update").strip(),
        "line": line,
        "message": body,
        "url": open_path(kind, hackathon_id),
        "icon": ICON,
        "badge": BADGE,
        "vibrate": style["vibrate"],
        "requireInteraction": style["require_interaction"],
        "actions": [{"action": "open", "title": style["action"]}, {"action": "dismiss", "title": "Later"}],
        "tag": "sltc-{}".format(hashlib.sha1("{}|{}|{}".format(kind, title, message).encode("utf-8")).hexdigest()[:16]),
        "timestamp": int(timezone.now().timestamp() * 1000),
    }


# ----------------------------------------------------------------- VAPID keys

_key_lock = threading.Lock()


def private_key_file():
    return os.path.join(str(settings.BASE_DIR), "webpush_vapid_private.pem")


def load_vapid():
    """The server's VAPID key pair (generated once if not configured)."""
    from py_vapid import Vapid01

    configured = os.environ.get("WEB_PUSH_VAPID_PRIVATE_KEY", "").strip()
    if configured:
        return Vapid01.from_pem(configured.replace("\\n", "\n").encode("utf-8"))
    path = private_key_file()
    with _key_lock:
        if not os.path.exists(path):
            vapid = Vapid01()
            vapid.generate_keys()
            vapid.save_key(path)
            logger.info("Generated a Web Push key at %s", path)
    return Vapid01.from_file(path)


def public_key():
    import base64

    from cryptography.hazmat.primitives import serialization

    raw = load_vapid().public_key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def contact():
    return os.environ.get("WEB_PUSH_CONTACT", "mailto:sltc-community@example.com")


# ------------------------------------------------------------------- delivery

def send_to_subscription(subscription, payload, vapid):
    """Send one push. Returns True on success; removes subscriptions the browser dropped."""
    from pywebpush import WebPushException, webpush

    try:
        webpush(
            subscription_info={"endpoint": subscription.endpoint, "keys": {"p256dh": subscription.p256dh, "auth": subscription.auth}},
            data=json.dumps(payload),
            vapid_private_key=vapid,
            vapid_claims={"sub": contact()},
            ttl=24 * 60 * 60,
            timeout=10,
        )
    except WebPushException as error:
        status = getattr(getattr(error, "response", None), "status_code", None)
        if status in (404, 410):
            subscription.delete()
        else:
            subscription.failure_count = min(subscription.failure_count + 1, 1000)
            subscription.save(update_fields=["failure_count"])
            logger.warning("Web push failed (%s) for subscription %s", status, subscription.pk)
        return False
    except Exception:  # network trouble must never break the site
        logger.exception("Web push failed for subscription %s", subscription.pk)
        return False
    subscription.failure_count = 0
    subscription.last_success_at = timezone.now()
    subscription.save(update_fields=["failure_count", "last_success_at"])
    return True


def deliver(items):
    """items: [(user_id, payload)]. Sends to every subscribed browser of each user."""
    from .models import WebPushSubscription

    if not items:
        return 0
    vapid = load_vapid()
    by_user = {}
    for subscription in WebPushSubscription.objects.filter(user_id__in={user_id for user_id, _ in items}):
        by_user.setdefault(subscription.user_id, []).append(subscription)
    sent = 0
    for user_id, payload in items:
        for subscription in by_user.get(user_id, []):
            sent += send_to_subscription(subscription, payload, vapid)
    return sent


def _deliver_in_background(items):
    try:
        deliver(items)
    finally:
        close_old_connections()


def notifications_created(notifications):
    """Queue pushes for new notifications once the surrounding transaction commits."""
    from .models import WebPushSubscription

    items = [
        (n.recipient_id, build_payload(n.title, n.message, n.kind, n.hackathon_id))
        for n in notifications if n.recipient_id
    ]
    if not items:
        return
    if not WebPushSubscription.objects.filter(user_id__in={user_id for user_id, _ in items}).exists():
        return

    def start():
        if getattr(settings, "WEB_PUSH_SYNC", False):
            deliver(items)
        else:
            threading.Thread(target=_deliver_in_background, args=(items,), daemon=True).start()

    transaction.on_commit(start)


@receiver(post_save, sender="sltc_portal.HackathonNotification")
def push_new_notification(sender, instance, created, raw=False, **kwargs):
    if created and not raw:
        notifications_created([instance])
