from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("sltc_portal", "0010_hackathon_problem_statement_reveal_at_and_more"),
    ]

    operations = [
        migrations.CreateModel(
            name="Certificate",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("certificate_id", models.CharField(max_length=40, unique=True)),
                ("recipient_name", models.CharField(max_length=160)),
                ("registration_number", models.CharField(blank=True, max_length=80)),
                ("department", models.CharField(blank=True, max_length=120)),
                ("college", models.CharField(blank=True, max_length=180)),
                ("certificate_type", models.CharField(max_length=120)),
                ("event_name", models.CharField(max_length=180)),
                ("event_category", models.CharField(blank=True, max_length=120)),
                ("event_description", models.TextField(blank=True)),
                ("event_date", models.DateField(blank=True, null=True)),
                ("completion_date", models.DateField(blank=True, null=True)),
                ("issue_date", models.DateField(blank=True, null=True)),
                ("event_mode", models.CharField(default="Offline", max_length=20)),
                ("template", models.CharField(default="classic-gold", max_length=40)),
                ("title", models.CharField(max_length=180)),
                ("description", models.TextField(blank=True)),
                ("achievement_statement", models.TextField(blank=True)),
                ("signatory_name", models.CharField(blank=True, max_length=160)),
                ("signatory_designation", models.CharField(blank=True, max_length=160)),
                ("second_signatory_name", models.CharField(blank=True, max_length=160)),
                ("second_signatory_designation", models.CharField(blank=True, max_length=160)),
                ("status", models.CharField(choices=[("draft", "Draft"), ("published", "Published"), ("revoked", "Revoked")], default="draft", max_length=12)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("published_at", models.DateTimeField(blank=True, null=True)),
                ("revoked_at", models.DateTimeField(blank=True, null=True)),
                ("revoked_reason", models.TextField(blank=True)),
                ("created_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="created_certificates", to=settings.AUTH_USER_MODEL)),
                ("recipient", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="certificates", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.CreateModel(
            name="CertificateAudit",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("action", models.CharField(max_length=40)),
                ("details", models.TextField(blank=True, default=dict)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("actor", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ("certificate", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="audit_events", to="sltc_portal.certificate")),
            ],
            options={"ordering": ["-created_at"]},
        ),
    ]
