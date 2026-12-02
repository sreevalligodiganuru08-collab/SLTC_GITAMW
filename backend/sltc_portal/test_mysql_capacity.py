"""Real InnoDB contention test; skipped on the default SQLite configuration."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest import skipUnless

from django.db import close_old_connections, connection
from django.test import TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .models import Hackathon, HackathonDomain, Team, User


@skipUnless(connection.vendor == "mysql", "Configure an isolated MySQL test database to run InnoDB contention tests.")
class MySQLRegistrationCapacityTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        lead = User.objects.create_user(
            username="capacity-lead", email="capacity-lead@example.com",
            password="test-password", full_name="Capacity Lead", role=User.Role.LEAD,
        )
        now = timezone.now()
        self.hackathon = Hackathon.objects.create(
            title="Single slot race", description="Concurrency test", created_by=lead,
            starts_at=now - timedelta(minutes=1), ends_at=now + timedelta(days=1),
            is_published=True, registration_limit=1, min_team_size=1, max_team_size=4,
        )
        self.domain = HackathonDomain.objects.create(
            hackathon=self.hackathon, name="Artificial Intelligence"
        )
        self.students = [User.objects.create_user(
            username="capacity-student-{}".format(index),
            email="capacity-student-{}@example.com".format(index),
            password="test-password", full_name="Student {}".format(index),
            role=User.Role.STUDENT,
        ) for index in (1, 2)]

    def test_only_one_concurrent_request_can_claim_the_last_team_slot(self):
        barrier = Barrier(2)
        hackathon_id = self.hackathon.pk
        domain_id = self.domain.pk
        user_ids = [student.pk for student in self.students]

        def register(index):
            close_old_connections()
            try:
                user = User.objects.get(pk=user_ids[index])
                client = APIClient()
                client.force_authenticate(user=user)
                barrier.wait(timeout=10)
                response = client.post(
                    "/api/hackathons/{}/teams/".format(hackathon_id),
                    {"name": "Concurrent team {}".format(index), "selected_domain_ids": [domain_id]},
                    format="json",
                )
                return response.status_code
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            statuses = list(executor.map(register, (0, 1)))

        self.assertEqual(sorted(statuses), [201, 400])
        self.assertEqual(Team.objects.filter(hackathon_id=hackathon_id).count(), 1)
