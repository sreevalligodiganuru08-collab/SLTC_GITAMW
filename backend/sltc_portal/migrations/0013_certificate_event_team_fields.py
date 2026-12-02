from django.db import migrations, models
import django.db.models.deletion


def migrate_hackathon_certificates(apps, schema_editor):
    HackathonCertificate = apps.get_model("sltc_portal", "HackathonCertificate")
    Certificate = apps.get_model("sltc_portal", "Certificate")
    for legacy in HackathonCertificate.objects.select_related(
        "registration__user", "registration__hackathon", "issued_by"
    ).all():
        registration = legacy.registration
        hackathon = registration.hackathon
        Certificate.objects.get_or_create(
            certificate_id=legacy.certificate_id,
            defaults={
                "recipient_id": registration.user_id,
                "hackathon_id": hackathon.id,
                "team_id": registration.team_id,
                "team_name": registration.team_name,
                "recipient_name": registration.user.full_name,
                "registration_number": registration.user.username,
                "college": "GITAMW Engineering College Autonomous, Proddatur",
                "certificate_type": legacy.category,
                "event_name": hackathon.title,
                "event_date": hackathon.starts_at.date(),
                "template": "classic-gold",
                "title": "Certificate of {}".format(legacy.category),
                "description": "is hereby recognized for participation in",
                "status": "published",
                "created_by_id": legacy.issued_by_id,
                "published_at": legacy.issued_at,
            },
        )


class Migration(migrations.Migration):
    dependencies = [
        ("sltc_portal", "0012_alter_hackathonauditlog_options_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="certificate",
            name="hackathon",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name="certificates", to="sltc_portal.hackathon"),
        ),
        migrations.AddField(
            model_name="certificate",
            name="team",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="certificates", to="sltc_portal.team"),
        ),
        migrations.AddField(
            model_name="certificate",
            name="team_name",
            field=models.CharField(blank=True, max_length=120),
        ),
        migrations.AddField(
            model_name="certificate",
            name="award_position",
            field=models.CharField(blank=True, max_length=120),
        ),
        migrations.RunPython(migrate_hackathon_certificates, migrations.RunPython.noop),
    ]
