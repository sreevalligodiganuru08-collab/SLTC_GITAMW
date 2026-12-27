"""API for pop-up notifications: device subscriptions and a "try it" sample push."""
import hashlib
import re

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
        subscription, created = WebPushSubscription.objects.update_or_create(
            endpoint_hash=endpoint_hash(endpoint),
            defaults={"user": request.user, "endpoint": endpoint, "p256dh": p256dh, "auth": auth,
                      "user_agent": user_agent, "failure_count": 0},
        )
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
