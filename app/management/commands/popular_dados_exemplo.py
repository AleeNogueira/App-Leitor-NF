"""
Popula o banco com notas fiscais FICTÍCIAS para demonstrar a consulta com RAG.

    python manage.py popular_dados_exemplo

Notas já lançadas (mesmo fornecedor + número) são ignoradas, então o comando
pode ser executado mais de uma vez.
"""

from django.core.management.base import BaseCommand

from app.services import RegistroInvalidoError, registrar_nota_fiscal

FATURADO = {"nome_completo": "JOÃO EXEMPLO DA SILVA", "cpf": "123.456.789-09"}

NOTAS = [
    {
        "fornecedor": {"razao_social": "AGRO PEÇAS CENTRO-OESTE LTDA", "nome_fantasia": "AGROPEÇAS", "cnpj": "11.222.333/0001-81"},
        "numero": "1001", "data_emissao": "2026-09-05", "tipo_despesa": "MANUTENÇÃO E OPERAÇÃO",
        "descricao_produtos": "Filtro de óleo, correia do alternador e mão de obra para revisão do trator John Deere",
        "valor_total": "2350.00",
        "parcelas": [
            {"data_vencimento": "2026-10-05", "valor": "1175.00"},
            {"data_vencimento": "2026-11-05", "valor": "1175.00"},
        ],
    },
    {
        "fornecedor": {"razao_social": "COMERCIAL DE SEMENTES PLANALTO S.A.", "nome_fantasia": "SEMENTES PLANALTO", "cnpj": "22.333.444/0001-05"},
        "numero": "58712", "data_emissao": "2026-09-18", "tipo_despesa": "INSUMOS AGRÍCOLAS",
        "descricao_produtos": "40 sacas de semente de soja e 10 sacas de semente de milho híbrido",
        "valor_total": "18900.00",
        "parcelas": [
            {"data_vencimento": "2026-10-18", "valor": "6300.00"},
            {"data_vencimento": "2026-11-18", "valor": "6300.00"},
            {"data_vencimento": "2026-12-18", "valor": "6300.00"},
        ],
    },
    {
        "fornecedor": {"razao_social": "POSTO RODOVIA BR-153 COMBUSTÍVEIS LTDA", "nome_fantasia": "", "cnpj": "33.444.555/0001-30"},
        "numero": "9921", "data_emissao": "2026-10-02", "tipo_despesa": "COMBUSTÍVEIS E LUBRIFICANTES",
        "descricao_produtos": "1.200 litros de óleo diesel S10 para as máquinas da fazenda",
        "valor_total": "7440.00",
        "parcelas": [],
    },
    {
        "fornecedor": {"razao_social": "AGRO PEÇAS CENTRO-OESTE LTDA", "nome_fantasia": "AGROPEÇAS", "cnpj": "11.222.333/0001-81"},
        "numero": "1088", "data_emissao": "2026-11-10", "tipo_despesa": "MANUTENÇÃO E OPERAÇÃO",
        "descricao_produtos": "Pneu dianteiro e reparo no sistema hidráulico da colheitadeira",
        "valor_total": "4120.50",
        "parcelas": [{"data_vencimento": "2026-12-10", "valor": "4120.50"}],
    },
    {
        "fornecedor": {"razao_social": "FERTILIZANTES BRASIL CENTRAL LTDA", "nome_fantasia": "FERTIBRAS", "cnpj": "44.555.666/0001-74"},
        "numero": "3305", "data_emissao": "2026-11-20", "tipo_despesa": "INSUMOS AGRÍCOLAS",
        "descricao_produtos": "8 toneladas de adubo NPK 04-14-08 e calcário dolomítico",
        "valor_total": "15600.00",
        "parcelas": [
            {"data_vencimento": "2026-12-20", "valor": "7800.00"},
            {"data_vencimento": "2027-01-20", "valor": "7800.00"},
        ],
    },
]


class Command(BaseCommand):
    help = "Cria notas fiscais fictícias para demonstrar a consulta com RAG."

    def handle(self, *args, **options):
        criadas = 0
        for nota in NOTAS:
            dados = {**nota, "faturado": FATURADO}
            try:
                resultado = registrar_nota_fiscal(dados)
            except RegistroInvalidoError as erro:
                self.stdout.write(self.style.WARNING(f"Ignorada: {erro}"))
                continue
            criadas += 1
            self.stdout.write(f"NF {resultado.nota.numero} lançada (ID {resultado.nota.pk}).")
        self.stdout.write(self.style.SUCCESS(f"{criadas} nota(s) de exemplo criada(s)."))
