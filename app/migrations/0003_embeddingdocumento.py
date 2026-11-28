from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("app", "0002_status_cadastros"),
    ]

    operations = [
        migrations.CreateModel(
            name="EmbeddingDocumento",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("chave", models.CharField(max_length=60, unique=True, verbose_name="Chave do documento")),
                ("hash_texto", models.CharField(max_length=64, verbose_name="Hash do texto")),
                ("modelo", models.CharField(max_length=100, verbose_name="Modelo de embedding")),
                ("vetor", models.JSONField(verbose_name="Vetor")),
                ("atualizado_em", models.DateTimeField(auto_now=True, verbose_name="Atualizado em")),
            ],
            options={
                "verbose_name": "Embedding de Documento",
                "verbose_name_plural": "Embeddings de Documentos",
                "ordering": ["chave"],
            },
        ),
    ]
