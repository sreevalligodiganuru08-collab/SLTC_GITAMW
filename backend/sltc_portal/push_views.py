"""API for pop-up notifications: device subscriptions and a "try it" sample push."""
import hashlib
import re
import time

from django.db import IntegrityError, OperationalError, transaction
from rest_framework import permissions, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from . import push
from .models import WebPushSubscription

KEY_PATTERN = re.compile(r"^[A-Za-z0-9_\-=]+$")

SAMPLES = {
    "urgent": ("Registration closes tonight!", "Only a few hours left to register for the hackathon."),
    "celebrate": ("Your certificate is ready", "Congratulations! Your participation certificate has been published."),
    "heads_up": ("Team request declined", "Your request to join the team was declined - other teams are still open."),
    "info": ("New announcement", "The SLTC community shared a new update for you."),
    "gentle": ("Hello from SLTC", "Pop-up notifications are working on this device."),
}


def endpoint_hash(endpoint):
    return hashlib.sha256(endpoint.encode("utf-8")).hexdigest()


class PushTestThrottle(UserRateThrottle):
    rate = "10/min"


class PushConfigView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        return Response({
            "public_key": push.public_key(),
            "devices": WebPushSubscription.objects.filter(user=request.user).count(),
        })


class PushSubscriptionView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        endpoint = str(request.data.get("endpoint") or "").strip()
        keys = request.data.get("keys") if isinstance(request.data.get("keys"), dict) else {}
        p256dh = str(keys.get("p256dh") or "").strip()
        auth = str(keys.get("auth") or "").strip()
        if not endpoint.startswith("https://") or len(endpoint) > 2000:
            raise ValidationError({"endpoint": "This browser sent an invalid push address."})
        if not (KEY_PATTERN.match(p256dh) and 40 <= len(p256dh) <= 255 and KEY_PATTERN.match(auth) and 8 <= len(auth) <= 255):
            raise ValidationError({"keys": "This browser sent invalid push keys."})
        user_agent = str(request.META.get("HTTP_USER_AGENT", ""))[:300]
        # A shared laptop moves to whoever signed in last.
        values = {"user": request.user, "endpoint": endpoint, "p256dh": p256dh, "auth": auth,
                  "user_agent": user_agent, "failure_count": 0}
        digest = endpoint_hash(endpoint)
        try:
            with transaction.atomic():
                _, created = WebPushSubscription.objects.update_or_create(endpoint_hash=digest, defaults=values)
        except (IntegrityError, OperationalError):
            # The same browser sent this twice at once (the other request created the row
            # or holds the lock): wait briefly and update the row it made.
            time.sleep(0.3)
            WebPushSubscription.objects.update_or_create(endpoint_hash=digest, defaults=values)
            created = False
        return Response(
            {"subscribed": True, "devices": WebPushSubscription.objects.filter(user=request.user).count()},
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )

    def delete(self, request):
        endpoint = str(request.data.get("endpoint") or "").strip()
        if endpoint:
            WebPushSubscription.objects.filter(user=request.user, endpoint_hash=endpoint_hash(endpoint)).delete()
        return Response({"subscribed": False, "devices": WebPushSubscription.objects.filter(user=request.user).count()})


class PushTestView(APIView):
    """Send yourself a sample pop-up in one of the moods (not saved as a notification)."""

    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [PushTestThrottle]

    def post(self, request):
        mood = str(request.data.get("mood") or "gentle")
        if mood not in SAMPLES:
            raise ValidationError({"mood": "Choose urgent, celebrate, heads_up, info or gentle."})
        if not WebPushSubscription.objects.filter(user=request.user).exists():
            raise ValidationError({"detail": "Turn on pop-up notifications on this device first."})
        title, message = SAMPLES[mood]
        payload = push.build_payload(title, message, kind="test", mood=mood)
        payload["url"] = "/portal"
        sent = push.deliver([(request.user.id, payload)])
        return Response({"sent": sent, "mood": mood})


def inbox_item(notification):
    payload = push.build_payload(notification.title, notification.message, notification.kind, notification.hackathon_id)
    return {
        "id": notification.id,
        "title": notification.title,
        "message": notification.message,
        "kind": notification.kind,
        "mood": payload["mood"],
        "emoji": payload["emoji"],
        "line": payload["line"],
        "tab": push.open_tab(notification.kind, notification.hackathon_id),
        "is_read": notification.is_read,
        "created_at": notification.created_at.isoformat(),
    }


class NotificationInboxView(APIView):
    """The signed-in user's own notifications (students and leads), newest first."""

    permission_classes = [permissions.IsAuthenticated]
    LIMIT = 30

    def get(self, request):
        from .models import HackathonNotification

        mine = HackathonNotification.objects.filter(recipient=request.user)
        rows = list(mine.order_by("-created_at", "-id")[: self.LIMIT])
        return Response({
            "unread": mine.filter(is_read=False).count(),
            "latest_id": rows[0].id if rows else 0,
            "items": [inbox_item(row) for row in rows],
        })


class NotificationReadAllView(APIView):
    """POST {"ids": [..]} marks those read; POST {} marks every notification read."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        from .models import HackathonNotification

        mine = HackathonNotification.objects.filter(recipient=request.user, is_read=False)
        ids = request.data.get("ids") if isinstance(request.data, dict) else None
        if ids is not None:
            if not isinstance(ids, list) or len(ids) > 200 or not all(isinstance(i, int) for i in ids):
                raise ValidationError({"ids": "Send a list of notification ids."})
            mine = mine.filter(id__in=ids)
        updated = mine.update(is_read=True)
        unread = HackathonNotification.objects.filter(recipient=request.user, is_read=False).count()
        return Response({"marked": updated, "unread": unread})
