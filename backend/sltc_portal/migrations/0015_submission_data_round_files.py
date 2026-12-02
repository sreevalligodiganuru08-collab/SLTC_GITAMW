from django.db import migrations, models
import sltc_portal.fields


class Migration(migrations.Migration):
    dependencies = [("sltc_portal", "0014_certificate_signatures")]

    operations = [
        migrations.AddField(
            model_name="hackathonsubmission", name="submission_data",
            field=sltc_portal.fields.JSONTextField(blank=True, default=dict),
        ),
        migrations.AddField(
            model_name="submissionfile", name="field_key",
            field=models.CharField(blank=True, max_length=64),
        ),
    ]
