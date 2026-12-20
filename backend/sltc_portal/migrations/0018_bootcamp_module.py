from django.db import migrations, models
import django.db.models.deletion
import sltc_portal.fields


class Migration(migrations.Migration):
    dependencies = [
        ("sltc_portal", "0017_alter_hackathonregistration_payment_status"),
    ]

    operations = [
        migrations.AddField(
            model_name="bootcamp",
            name="short_description",
            field=models.CharField(blank=True, max_length=240),
        ),
        migrations.AddField(model_name="bootcamp", name="registration_opens_at", field=models.DateTimeField(blank=True, null=True)),
        migrations.AddField(model_name="bootcamp", name="banner", field=models.FileField(blank=True, upload_to="bootcamps/banners/")),
        migrations.AddField(model_name="bootcamp", name="topics", field=sltc_portal.fields.JSONTextField(blank=True, default=list)),
        migrations.AddField(model_name="bootcamp", name="agenda", field=sltc_portal.fields.JSONTextField(blank=True, default=list)),
        migrations.AddField(model_name="bootcamp", name="instructor", field=models.CharField(blank=True, max_length=160)),
        migrations.AddField(model_name="bootcamp", name="venue_or_mode", field=models.CharField(blank=True, max_length=240)),
        migrations.AddField(model_name="bootcamp", name="eligibility", field=models.TextField(blank=True)),
        migrations.AddField(model_name="bootcamp", name="eligible_departments", field=sltc_portal.fields.JSONTextField(blank=True, default=list)),
        migrations.AddField(model_name="bootcamp", name="eligible_years", field=sltc_portal.fields.JSONTextField(blank=True, default=list)),
        migrations.AddField(model_name="bootcamp", name="max_participants", field=models.PositiveIntegerField(blank=True, null=True)),
        migrations.AddField(model_name="bootcamp", name="certificate_available", field=models.BooleanField(default=False)),
        migrations.AddField(model_name="bootcampregistration", name="student_name", field=models.CharField(blank=True, max_length=160)),
        migrations.AddField(model_name="bootcampregistration", name="college_id", field=models.CharField(blank=True, max_length=80)),
        migrations.AddField(model_name="bootcampregistration", name="department", field=models.CharField(blank=True, max_length=120)),
        migrations.AddField(model_name="bootcampregistration", name="year_of_study", field=models.CharField(blank=True, max_length=40)),
        migrations.AddField(model_name="bootcampregistration", name="phone_number", field=models.CharField(blank=True, max_length=30)),
        migrations.AddField(model_name="bootcampregistration", name="status", field=models.CharField(choices=[("pending", "Pending"), ("approved", "Approved"), ("rejected", "Rejected")], default="pending", max_length=12)),
        migrations.AddField(model_name="bootcampregistration", name="attendance_status", field=models.CharField(choices=[("not_marked", "Not marked"), ("present", "Present"), ("absent", "Absent")], default="not_marked", max_length=12)),
        migrations.AddField(model_name="bootcampregistration", name="participation_status", field=models.CharField(blank=True, max_length=30)),
        migrations.AddField(model_name="bootcampregistration", name="remarks", field=models.TextField(blank=True)),
        migrations.AddField(model_name="bootcampregistration", name="certificate_eligible", field=models.BooleanField(default=False)),
        migrations.CreateModel(
            name="BootcampFeedback",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("overall_rating", models.PositiveSmallIntegerField()),
                ("content_rating", models.PositiveSmallIntegerField()),
                ("instructor_rating", models.PositiveSmallIntegerField()),
                ("organization_rating", models.PositiveSmallIntegerField()),
                ("comments", models.TextField(blank=True)),
                ("suggestions", models.TextField(blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("bootcamp", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="feedback", to="sltc_portal.bootcamp")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to="sltc_portal.user")),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.AddConstraint(
            model_name="bootcampfeedback",
            constraint=models.UniqueConstraint(fields=("user", "bootcamp"), name="unique_bootcamp_feedback"),
        ),
    ]
