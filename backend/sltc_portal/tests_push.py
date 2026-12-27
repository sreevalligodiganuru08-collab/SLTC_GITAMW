"""Pop-up (Web Push) notifications: subscriptions, moods and delivery hooks."""
import json
import os
import shutil
from tempfile import mkdtemp
from unittest import mock

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from . import push
from .models import HackathonNotification, User, WebPushSubscription

P256DH = "BNcRdreALRFXTkOOUHK1EtK2wtaz5Ry4YfYCA_0QTpQtUbVlUls0VJXg7A8u-Ts1XbjhazAkj7I99e8QcYP7DkM"
AUTH = "tBHItJI5svbpez7KI4CCXg"


class FakeResponse:
    def __init__(self, status_code):
        self.status_code = status_code


@override_settings(WEB_PUSH_SYNC=True)
class WebPushTests(TestCase):
    def setUp(self):
        key_dir = mkdtemp()
        self.addCleanup(shutil.rmtree, key_dir, True)
        patcher = mock.patch.object(push, "private_key_file", return_value=os.path.join(key_dir, "vapid.pem"))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.student = User.objects.create_user(
            username="pushstudent", email="pushstudent@example.com", password="SafePass!2026",
            full_name="Push Student", role=User.Role.STUDENT,
        )
        self.other = User.objects.create_user(
            username="pushother", email="pushother@example.com", password="SafePass!2026",
            full_name="Push Other", role=User.Role.STUDENT,
        )
        self.client = APIClient()
        self.client.force_authenticate(self.student)

    def subscribe(self, endpoint="https://fcm.googleapis.com/fcm/send/abc123", client=None):
        return (client or self.client).post("/api/push/subscriptions/", {
            "endpoint": endpoint, "keys": {"p256dh": P256DH, "auth": AUTH},
        }, format="json")

    def test_config_gives_a_stable_public_key(self):
        first = self.client.get("/api/push/config/")
        self.assertEqual(first.status_code, 200)
        self.assertEqual(len(first.data["public_key"]), 87)  # 65-byte P-256 point, base64url
        self.assertEqual(self.client.get("/api/push/config/").data["public_key"], first.data["public_key"])
        self.assertEqual(APIClient().get("/api/push/config/").status_code in (401, 403), True)

    def test_subscribe_is_validated_idempotent_and_moves_between_users(self):
        self.assertEqual(self.subscribe().status_code, 201)
        self.assertEqual(self.subscribe().status_code, 200)
        self.assertEqual(WebPushSubscription.objects.count(), 1)
        for bad in ({"endpoint": "http://insecure.example/x", "keys": {"p256dh": P256DH, "auth": AUTH}},
                    {"endpoint": "https://push.example/x", "keys": {"p256dh": "bad key!", "auth": AUTH}},
                    {"endpoint": "https://push.example/x"}):
            self.assertEqual(self.client.post("/api/push/subscriptions/", bad, format="json").status_code, 400)
        other_client = APIClient()
        other_client.force_authenticate(self.other)
        self.subscribe(client=other_client)
        self.assertEqual(WebPushSubscription.objects.get().user, self.other)
        other_client.delete("/api/push/subscriptions/", {"endpoint": "https://fcm.googleapis.com/fcm/send/abc123"}, format="json")
        self.assertFalse(WebPushSubscription.objects.exists())

    def test_moods_follow_the_intensity_of_the_message(self):
        cases = [
            ("schedule", "Round 2 deadline", "Submissions close tonight at 9 PM.", "urgent"),
            ("certificate", "Certificate published", "Your certificate is ready.", "celebrate"),
            ("results", "Results are out", "See the leaderboard.", "celebrate"),
            ("team", "Join request declined", "The team leader declined your request.", "heads_up"),
            ("announcement", "Community meetup", "Join us for a chat about open source.", "info"),
            ("update", "Profile", "Your profile was updated.", "gentle"),
        ]
        for kind, title, message, mood in cases:
            self.assertEqual(push.classify(kind, title, message), mood, title)
        urgent = push.build_payload("Round 2 deadline", "Submissions close tonight.", "schedule", hackathon_id=4)
        self.assertTrue(urgent["title"].startswith("🚨 "))
        self.assertTrue(urgent["requireInteraction"])
        self.assertEqual(urgent["url"], "/portal?open=hackathons")
        party = push.build_payload("Certificate published", "Ready!", "certificate")
        self.assertTrue(party["title"].startswith("🎉 "))
        self.assertFalse(party["requireInteraction"])
        self.assertEqual(party["url"], "/portal?open=certificates")
        long_one = push.build_payload("x", "y" * 900)
        self.assertLess(len(json.dumps(long_one).encode("utf-8")), 3000)

    @mock.patch("pywebpush.webpush")
    def test_new_notifications_are_pushed_including_bulk_ones(self, webpush):
        self.subscribe()
        with self.captureOnCommitCallbacks(execute=True):
            HackathonNotification.objects.create(
                recipient=self.student, title="Results are out", message="Congratulations, you won!", kind="results",
            )
        self.assertEqual(webpush.call_count, 1)
        sent = json.loads(webpush.call_args.kwargs["data"])
        self.assertEqual(sent["mood"], "celebrate")
        self.assertEqual(webpush.call_args.kwargs["subscription_info"]["keys"]["auth"], AUTH)

        with self.captureOnCommitCallbacks(execute=True):
            HackathonNotification.objects.bulk_create([
                HackathonNotification(recipient=self.student, title="Deadline today", message="Hurry!", kind="schedule"),
                HackathonNotification(recipient=self.other, title="Deadline today", message="Hurry!", kind="schedule"),
            ])
        self.assertEqual(webpush.call_count, 2)  # only the subscribed student has a device
        self.assertEqual(json.loads(webpush.call_args.kwargs["data"])["mood"], "urgent")
        self.assertIsNotNone(WebPushSubscription.objects.get().last_success_at)

    @mock.patch("pywebpush.webpush")
    def test_no_device_means_no_push_work(self, webpush):
        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            HackathonNotification.objects.create(recipient=self.student, title="Hi", message="There")
        self.assertEqual(callbacks, [])
        webpush.assert_not_called()

    @mock.patch("pywebpush.webpush")
    def test_expired_devices_are_removed_and_failures_do_not_break_the_site(self, webpush):
        from pywebpush import WebPushException

        self.subscribe()
        webpush.side_effect = WebPushException("gone", response=FakeResponse(410))
        with self.captureOnCommitCallbacks(execute=True):
            HackathonNotification.objects.create(recipient=self.student, title="Hi", message="There")
        self.assertFalse(WebPushSubscription.objects.exists())

        self.subscribe()
        webpush.side_effect = ConnectionError("offline")
        with self.captureOnCommitCallbacks(execute=True):
            notification = HackathonNotification.objects.create(recipient=self.student, title="Hi", message="Again")
        self.assertTrue(HackathonNotification.objects.filter(pk=notification.pk).exists())
        self.assertTrue(WebPushSubscription.objects.exists())

    @mock.patch("pywebpush.webpush")
    def test_try_it_sends_a_sample_in_the_chosen_mood(self, webpush):
        self.assertEqual(self.client.post("/api/push/test/", {"mood": "urgent"}, format="json").status_code, 400)
        self.subscribe()
        response = self.client.post("/api/push/test/", {"mood": "urgent"}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["sent"], 1)
        self.assertEqual(json.loads(webpush.call_args.kwargs["data"])["mood"], "urgent")
        self.assertEqual(self.client.post("/api/push/test/", {"mood": "nope"}, format="json").status_code, 400)
        self.assertFalse(HackathonNotification.objects.exists())
