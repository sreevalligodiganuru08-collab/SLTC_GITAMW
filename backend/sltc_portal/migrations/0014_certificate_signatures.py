from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("sltc_portal", "0013_certificate_event_team_fields")]

    operations = [
        migrations.AddField(
            model_name="certificate",
            name="community_lead_signature",
            field=models.ImageField(blank=True, upload_to="certificates/signatures/"),
        ),
        migrations.AddField(
            model_name="certificate",
            name="community_member_signature",
            field=models.ImageField(blank=True, upload_to="certificates/signatures/"),
        ),
    ]
