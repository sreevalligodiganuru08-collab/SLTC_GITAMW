import json

from django.core import serializers
from django.db import connection
from django.test import TestCase

from .models import HackathonAuditLog, User


class JSONTextFieldSerializationTests(TestCase):
    """dumpdata/loaddata must carry JSONTextField values across unchanged."""

    VALUES = [
        {"Problem understanding": 9, "Innovation": 8, "nested": {"ok": True, "note": None, "ratio": 0.75}},
        ["Definitely", "Maybe", "No"],
        {"changes": ["Final Presentation End Time updated"], "empty": {}, "list": []},
        {"తెలుగు": "ಕನ್ನಡ ✓", "quote": "it's \"quoted\"", "emoji": "🎉"},
        "Maybe",
        42,
        12.5,
        True,
        False,
        [],
        {},
    ]

    def setUp(self):
        self.actor = User.objects.create_user(
            username="jsonactor", email="jsonactor@example.com", password="SafePass!2026",
            full_name="Json Actor", role=User.Role.LEAD,
        )
        self.logs = [
            HackathonAuditLog.objects.create(actor=self.actor, action="test", details=value)
            for value in self.VALUES
        ]

    def raw_details(self):
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT id, details FROM sltc_portal_hackathonauditlog ORDER BY id"
            )
            return cursor.fetchall()

    def test_export_writes_valid_json(self):
        exported = json.loads(serializers.serialize("json", HackathonAuditLog.objects.order_by("pk")))
        self.assertEqual(len(exported), len(self.VALUES))
        for item, expected in zip(exported, self.VALUES):
            written = item["fields"]["details"]
            if isinstance(expected, (bool, int, float)):
                # Django writes numbers and booleans natively instead of calling value_to_string.
                self.assertEqual(written, expected)
            else:
                self.assertIsInstance(written, str)
                self.assertEqual(json.loads(written), expected)

    def test_export_and_reimport_keep_values_and_stored_text(self):
        raw_before = self.raw_details()
        exported = serializers.serialize("json", HackathonAuditLog.objects.order_by("pk"))
        HackathonAuditLog.objects.all().delete()  # test database only

        for item in serializers.deserialize("json", exported):
            item.save()

        reloaded = list(HackathonAuditLog.objects.order_by("pk"))
        self.assertEqual([log.pk for log in reloaded], [log.pk for log in self.logs])
        self.assertEqual([log.details for log in reloaded], self.VALUES)
        self.assertEqual(self.raw_details(), raw_before)
