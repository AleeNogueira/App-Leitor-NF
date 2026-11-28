"""
Base de conhecimento do RAG: transforma os registros do banco em "documentos"
de texto que podem ser recuperados (por palavra-chave ou por embeddings) e
enviados como contexto para o LLM.

Tipos de documento gerados:
- NOTA       -> uma nota fiscal (conta a pagar) com fornecedor, faturado,
                classificação, produtos, valor e parcelas;
- FORNECEDOR -> cadastro do fornecedor + totais das notas dele;
- FATURADO   -> cadastro do faturado + totais das notas dele;
- DESPESA    -> classificação de despesa + totais das notas classificadas;
- RESUMO     -> visão geral (quantidade de notas, total, parcelas em aberto).
"""

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from django.utils import timezone

from app.models import STATUS_ATIVO, Faturado, Fornecedor, NotaFiscal, TipoDespesa


@dataclass(frozen=True)
class Documento:
    chave: str  # identificador único e estável (ex.: "nota:12")
    tipo: str  # NOTA, FORNECEDOR, FATURADO, DESPESA ou RESUMO
    titulo: str
    texto: str

    @property
    def conteudo(self):
        """Texto completo usado na busca e enviado ao LLM."""
        return f"{self.titulo}\n{self.texto}"


def moeda(valor):
    """Decimal('1234.5') -> 'R$ 1.234,50'."""
    texto = f"{Decimal(valor or 0):,.2f}"
    return "R$ " + texto.replace(",", "X").replace(".", ",").replace("X", ".")


def _data(valor):
    return valor.strftime("%d/%m/%Y") if valor else "-"


def _situacao(status):
    return "ativo" if status == STATUS_ATIVO else "inativo (excluído logicamente)"


def _resumo_notas(notas):
    """Linhas curtas com as notas de um cadastro (para os documentos agregados)."""
    if not notas:
        return "Nenhuma nota fiscal lançada."
    return "\n".join(
        f"- NF {n.numero} emitida em {_data(n.data_emissao)}, valor {moeda(n.valor_total)}, "
        f"fornecedor {n.fornecedor.razao_social}, faturado {n.faturado.nome_completo}, "
        f"despesa {', '.join(t.nome for t in n.tipos_despesa.all()) or 'não classificada'}"
        for n in notas
    )


def _totais(notas):
    total = sum((n.valor_total for n in notas), Decimal("0"))
    em_aberto = sum(
        (p.valor for n in notas for p in n.parcelas.all() if not p.pago), Decimal("0")
    )
    return total, em_aberto


def _documento_nota(nota):
    fornecedor = nota.fornecedor
    faturado = nota.faturado
    despesas = ", ".join(t.nome for t in nota.tipos_despesa.all()) or "não classificada"
    parcelas = list(nota.parcelas.all())
    linhas_parcelas = "\n".join(
        f"- Parcela {p.numero_parcela}: vencimento {_data(p.data_vencimento)}, "
        f"valor {moeda(p.valor)}, {'PAGA' if p.pago else 'EM ABERTO'}"
        for p in parcelas
    ) or "- Nenhuma parcela registrada."
    fantasia = f" (nome fantasia: {fornecedor.nome_fantasia})" if fornecedor.nome_fantasia else ""

    texto = (
        f"Nota fiscal número {nota.numero} (ID {nota.pk}), registrada como conta a pagar.\n"
        f"Fornecedor (emitente): {fornecedor.razao_social}{fantasia}, CNPJ {fornecedor.cnpj}.\n"
        f"Faturado (destinatário): {faturado.nome_completo}, CPF {faturado.cpf}.\n"
        f"Data de emissão: {_data(nota.data_emissao)}.\n"
        f"Classificação da despesa: {despesas}.\n"
        f"Descrição dos produtos/serviços: {nota.descricao_produtos or '-'}.\n"
        f"Valor total da nota: {moeda(nota.valor_total)}.\n"
        f"Quantidade de parcelas: {len(parcelas)}.\n"
        f"{linhas_parcelas}"
    )
    return Documento(
        chave=f"nota:{nota.pk}",
        tipo="NOTA",
        titulo=f"Nota fiscal {nota.numero} - {fornecedor.razao_social}",
        texto=texto,
    )


def _documento_cadastro(chave, tipo, titulo, cabecalho, notas):
    total, em_aberto = _totais(notas)
    texto = (
        f"{cabecalho}\n"
        f"Quantidade de notas fiscais: {len(notas)}.\n"
        f"Valor total das notas: {moeda(total)}.\n"
        f"Valor de parcelas em aberto (a pagar): {moeda(em_aberto)}.\n"
        f"Notas fiscais:\n{_resumo_notas(notas)}"
    )
    return Documento(chave=chave, tipo=tipo, titulo=titulo, texto=texto)


def _documento_resumo(notas):
    total, em_aberto = _totais(notas)
    hoje = timezone.localdate()
    parcelas_abertas = sorted(
        (p for n in notas for p in n.parcelas.all() if not p.pago),
        key=lambda p: p.data_vencimento,
    )
    vencidas = [p for p in parcelas_abertas if p.data_vencimento < hoje]
    proximas = [p for p in parcelas_abertas if p.data_vencimento >= hoje][:10]

    def _linha(p):
        return (
            f"- NF {p.nota_fiscal.numero} ({p.nota_fiscal.fornecedor.razao_social}), "
            f"parcela {p.numero_parcela}, vencimento {_data(p.data_vencimento)}, {moeda(p.valor)}"
        )

    datas = [n.data_emissao for n in notas]
    periodo = f"de {_data(min(datas))} a {_data(max(datas))}" if datas else "sem notas"
    texto = (
        f"Resumo geral do banco de dados em {_data(hoje)}.\n"
        f"Total de notas fiscais lançadas: {len(notas)} (período de emissão {periodo}).\n"
        f"Fornecedores cadastrados: {Fornecedor.objects.count()}. "
        f"Faturados cadastrados: {Faturado.objects.count()}. "
        f"Tipos de despesa cadastrados: {TipoDespesa.objects.count()}.\n"
        f"Valor total de todas as notas: {moeda(total)}.\n"
        f"Total de parcelas em aberto (contas a pagar): {moeda(em_aberto)}.\n"
        f"Parcelas vencidas e não pagas: {len(vencidas)}.\n"
        + ("\n".join(_linha(p) for p in vencidas) + "\n" if vencidas else "")
        + "Próximos vencimentos:\n"
        + ("\n".join(_linha(p) for p in proximas) if proximas else "- Nenhum vencimento futuro.")
    )
    return Documento(
        chave="resumo:geral",
        tipo="RESUMO",
        titulo="Resumo geral das contas a pagar (totais, vencimentos e parcelas em aberto)",
        texto=texto,
    )


def gerar_documentos():
    """Lê o banco de dados e devolve a lista de documentos da base de conhecimento."""
    notas = list(
        NotaFiscal.objects.select_related("fornecedor", "faturado").prefetch_related(
            "tipos_despesa", "parcelas"
        )
    )

    por_fornecedor = defaultdict(list)
    por_faturado = defaultdict(list)
    por_despesa = defaultdict(list)
    for nota in notas:
        por_fornecedor[nota.fornecedor_id].append(nota)
        por_faturado[nota.faturado_id].append(nota)
        for tipo in nota.tipos_despesa.all():
            por_despesa[tipo.pk].append(nota)

    documentos = [_documento_nota(n) for n in notas]

    for f in Fornecedor.objects.all():
        fantasia = f" Nome fantasia: {f.nome_fantasia}." if f.nome_fantasia else ""
        documentos.append(
            _documento_cadastro(
                f"fornecedor:{f.pk}",
                "FORNECEDOR",
                f"Fornecedor {f.razao_social}",
                f"Fornecedor {f.razao_social} (ID {f.pk}), CNPJ {f.cnpj}.{fantasia} "
                f"Cadastro {_situacao(f.status)}.",
                por_fornecedor.get(f.pk, []),
            )
        )

    for fat in Faturado.objects.all():
        documentos.append(
            _documento_cadastro(
                f"faturado:{fat.pk}",
                "FATURADO",
                f"Faturado {fat.nome_completo}",
                f"Faturado (pessoa para quem as notas foram emitidas) {fat.nome_completo} "
                f"(ID {fat.pk}), CPF {fat.cpf}. Cadastro {_situacao(fat.status)}.",
                por_faturado.get(fat.pk, []),
            )
        )

    for tipo in TipoDespesa.objects.all():
        documentos.append(
            _documento_cadastro(
                f"despesa:{tipo.pk}",
                "DESPESA",
                f"Tipo de despesa {tipo.nome}",
                f"Classificação de despesa {tipo.nome} (ID {tipo.pk}). "
                f"Cadastro {_situacao(tipo.status)}.",
                por_despesa.get(tipo.pk, []),
            )
        )

    if notas:
        documentos.append(_documento_resumo(notas))

    return documentos
