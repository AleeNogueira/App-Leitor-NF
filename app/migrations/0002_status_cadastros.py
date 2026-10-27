from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("app", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="faturado",
            name="status",
            field=models.CharField(
                choices=[("ATIVO", "Ativo"), ("INATIVO", "Inativo")],
                default="ATIVO",
                max_length=7,
                verbose_name="Status",
            ),
        ),
        migrations.AddField(
            model_name="fornecedor",
            name="status",
            field=models.CharField(
                choices=[("ATIVO", "Ativo"), ("INATIVO", "Inativo")],
                default="ATIVO",
                max_length=7,
                verbose_name="Status",
            ),
        ),
        migrations.AddField(
            model_name="tipodespesa",
            name="status",
            field=models.CharField(
                choices=[("ATIVO", "Ativo"), ("INATIVO", "Inativo")],
                default="ATIVO",
                max_length=7,
                verbose_name="Status",
            ),
        ),
    ]
