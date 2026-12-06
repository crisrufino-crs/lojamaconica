"""Zera as Pranchas de cobrança enviadas nos testes de 06/12/2026, para a numeração começar em 001."""
from django.db import migrations


def zerar(apps, schema_editor):
    apps.get_model("gestao", "PranchaCobranca").objects.filter(enviada_em__date__lte="2026-12-06").delete()


class Migration(migrations.Migration):
    dependencies = [("gestao", "0013_irmao_marcado_inadimplente")]
    operations = [migrations.RunPython(zerar, migrations.RunPython.noop)]
