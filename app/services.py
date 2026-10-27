"""
Regras de negócio da 2ª etapa (análise dos dados extraídos).

Fluxo:
1. ``consultar_existencia`` -> consulta no banco se o FORNECEDOR, o FATURADO e a
   classificação da DESPESA já existem (e devolve o ID quando existem).
2. ``registrar_nota_fiscal`` -> cria o que não existe (fornecedor, faturado,
   despesa), cria o registro do movimento (NotaFiscal = conta a pagar) e a(s)
   sua(s) parcela(s), tudo dentro de uma única transação.
"""

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils.dateparse import parse_date

from .models import (
    STATUS_ATIVO,
    STATUS_INATIVO,
    Faturado,
    Fornecedor,
    NotaFiscal,
    Parcela,
    TipoDespesa,
)


class RegistroInvalidoError(Exception):
    """Dados extraídos incompletos/inválidos ou nota fiscal já lançada."""


@dataclass
class ResultadoRegistro:
    nota: NotaFiscal
    fornecedor: Fornecedor
    faturado: Faturado
    despesa: TipoDespesa
    fornecedor_criado: bool
    faturado_criado: bool
    despesa_criada: bool
    # Cadastros que estavam INATIVOS e foram reativados no lançamento.
    reativados: list = field(default_factory=list)


# --------------------------------------------------------------------------
# Normalização
# --------------------------------------------------------------------------

def _texto(valor):
    return str(valor if valor is not None else "").strip()


def _digitos(valor):
    return re.sub(r"\D", "", _texto(valor))


def _dict(valor):
    return valor if isinstance(valor, dict) else {}


def formatar_cnpj(valor):
    """11222333000144 -> 11.222.333/0001-44 (se não tiver 14 dígitos, mantém)."""
    d = _digitos(valor)
    if len(d) == 14:
        return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"
    return _texto(valor)


def formatar_cpf(valor):
    """11122233344 -> 111.222.333-44 (se não tiver 11 dígitos, mantém)."""
    d = _digitos(valor)
    if len(d) == 11:
        return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"
    return _texto(valor)


def normalizar_despesa(valor):
    """Remove espaços extras e padroniza em maiúsculas (ex.: MANUTENÇÃO E OPERAÇÃO)."""
    return " ".join(_texto(valor).split()).upper()


# --------------------------------------------------------------------------
# Consultas no banco
# --------------------------------------------------------------------------

def buscar_fornecedor(cnpj):
    cnpj = _texto(cnpj)
    if not cnpj:
        return None
    candidatos = {cnpj, formatar_cnpj(cnpj), _digitos(cnpj)}
    return Fornecedor.objects.filter(cnpj__in=candidatos).first()


def buscar_faturado(cpf):
    cpf = _texto(cpf)
    if not cpf:
        return None
    candidatos = {cpf, formatar_cpf(cpf), _digitos(cpf)}
    return Faturado.objects.filter(cpf__in=candidatos).first()


def buscar_despesa(nome):
    nome = normalizar_despesa(nome)
    if not nome:
        return None
    return TipoDespesa.objects.filter(nome=nome).first()


def _item_consulta(chave, rotulo, nome, documento_rotulo, documento, objeto):
    return {
        "chave": chave,
        "rotulo": rotulo,
        "nome": nome,
        "documento_rotulo": documento_rotulo,
        "documento": documento,
        "existe": objeto is not None,
        "id": objeto.pk if objeto is not None else None,
        "inativo": objeto is not None and objeto.status == STATUS_INATIVO,
    }


def consultar_existencia(dados):
    """
    Consulta no banco de dados se fornecedor, faturado e despesa existem.

    Retorna uma lista (na ordem de exibição) de dicionários com:
    chave, rotulo, nome, documento_rotulo, documento, existe (bool) e id.
    """
    fornecedor_dados = _dict(dados.get("fornecedor"))
    faturado_dados = _dict(dados.get("faturado"))

    fornecedor = buscar_fornecedor(fornecedor_dados.get("cnpj"))
    faturado = buscar_faturado(faturado_dados.get("cpf"))
    despesa = buscar_despesa(dados.get("tipo_despesa"))

    return [
        _item_consulta(
            "fornecedor",
            "FORNECEDOR",
            _texto(fornecedor_dados.get("razao_social")),
            "CNPJ",
            formatar_cnpj(fornecedor_dados.get("cnpj")),
            fornecedor,
        ),
        _item_consulta(
            "faturado",
            "FATURADO",
            _texto(faturado_dados.get("nome_completo")),
            "CPF",
            formatar_cpf(faturado_dados.get("cpf")),
            faturado,
        ),
        _item_consulta(
            "despesa",
            "DESPESA",
            normalizar_despesa(dados.get("tipo_despesa")),
            "",
            "",
            despesa,
        ),
    ]


# --------------------------------------------------------------------------
# Validação dos dados extraídos
# --------------------------------------------------------------------------

def _parse_data(valor, descricao):
    try:
        data = parse_date(_texto(valor))
    except ValueError:
        data = None
    if data is None:
        raise RegistroInvalidoError(f"{descricao} inválida ou não encontrada na nota.")
    return data


def _parse_valor(valor, descricao):
    texto = _texto(valor).replace("R$", "").replace(" ", "")
    if "," in texto:  # formato brasileiro: 1.234,56
        texto = texto.replace(".", "").replace(",", ".")
    try:
        numero = Decimal(texto).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        raise RegistroInvalidoError(f"{descricao} inválido ou não encontrado na nota.")
    if numero < 0:
        raise RegistroInvalidoError(f"{descricao} não pode ser negativo.")
    return numero


def _validar(dados):
    fornecedor = _dict(dados.get("fornecedor"))
    faturado = _dict(dados.get("faturado"))

    razao_social = _texto(fornecedor.get("razao_social"))
    cnpj = formatar_cnpj(fornecedor.get("cnpj"))
    nome_faturado = _texto(faturado.get("nome_completo"))
    cpf = formatar_cpf(faturado.get("cpf"))
    despesa = normalizar_despesa(dados.get("tipo_despesa"))
    numero = _texto(dados.get("numero"))
    descricao_produtos = _texto(dados.get("descricao_produtos"))

    if not razao_social or not cnpj:
        raise RegistroInvalidoError("Razão social e CNPJ do fornecedor são obrigatórios.")
    if len(cnpj) > 18:
        raise RegistroInvalidoError("CNPJ do fornecedor inválido.")
    if not nome_faturado or not cpf:
        raise RegistroInvalidoError("Nome e CPF do faturado são obrigatórios.")
    if len(cpf) > 14:
        raise RegistroInvalidoError("CPF do faturado inválido.")
    if not despesa:
        raise RegistroInvalidoError("A classificação da despesa não foi encontrada na nota.")
    if not numero:
        raise RegistroInvalidoError("O número da nota fiscal não foi encontrado.")

    data_emissao = _parse_data(dados.get("data_emissao"), "Data de emissão")
    valor_total = _parse_valor(dados.get("valor_total"), "Valor total")

    parcelas = []
    parcelas_dados = dados.get("parcelas")
    if not isinstance(parcelas_dados, list):
        parcelas_dados = []
    for indice, parcela in enumerate(parcelas_dados, start=1):
        parcela = _dict(parcela)
        parcelas.append(
            {
                "data_vencimento": _parse_data(
                    parcela.get("data_vencimento"), f"Data de vencimento da parcela {indice}"
                ),
                "valor": _parse_valor(parcela.get("valor"), f"Valor da parcela {indice}"),
            }
        )
    if not parcelas:
        # Parcela única: vence na emissão e tem o valor total da nota.
        parcelas.append({"data_vencimento": data_emissao, "valor": valor_total})

    return {
        "razao_social": razao_social,
        "nome_fantasia": _texto(fornecedor.get("nome_fantasia")),
        "cnpj": cnpj,
        "nome_faturado": nome_faturado,
        "cpf": cpf,
        "despesa": despesa,
        "numero": numero,
        "data_emissao": data_emissao,
        "descricao_produtos": descricao_produtos,
        "valor_total": valor_total,
        "parcelas": parcelas,
    }


# --------------------------------------------------------------------------
# Lançamento
# --------------------------------------------------------------------------

def _reativar_se_inativo(objeto, rotulo, reativados):
    """Uma nota fiscal real usa o cadastro; se ele estava INATIVO, é reativado."""
    if objeto.status == STATUS_INATIVO:
        objeto.status = STATUS_ATIVO
        objeto.save(update_fields=["status"])
        reativados.append(rotulo)


@transaction.atomic
def registrar_nota_fiscal(dados):
    """
    Cria (se necessário) fornecedor, faturado e despesa e lança a nota fiscal
    com suas parcelas. Se qualquer passo falhar, nada é gravado.
    """
    v = _validar(dados)
    reativados = []

    fornecedor = buscar_fornecedor(v["cnpj"])
    fornecedor_criado = fornecedor is None
    if fornecedor_criado:
        fornecedor = Fornecedor.objects.create(
            razao_social=v["razao_social"],
            nome_fantasia=v["nome_fantasia"],
            cnpj=v["cnpj"],
        )
    else:
        _reativar_se_inativo(fornecedor, "Fornecedor", reativados)

    faturado = buscar_faturado(v["cpf"])
    faturado_criado = faturado is None
    if faturado_criado:
        faturado = Faturado.objects.create(nome_completo=v["nome_faturado"], cpf=v["cpf"])
    else:
        _reativar_se_inativo(faturado, "Faturado", reativados)

    despesa = buscar_despesa(v["despesa"])
    despesa_criada = despesa is None
    if despesa_criada:
        despesa = TipoDespesa.objects.create(nome=v["despesa"])
    else:
        _reativar_se_inativo(despesa, "Despesa", reativados)

    if NotaFiscal.objects.filter(fornecedor=fornecedor, numero=v["numero"]).exists():
        raise RegistroInvalidoError(
            f"A nota fiscal {v['numero']} do fornecedor {fornecedor} já foi lançada."
        )

    nota = NotaFiscal.objects.create(
        fornecedor=fornecedor,
        faturado=faturado,
        numero=v["numero"],
        data_emissao=v["data_emissao"],
        descricao_produtos=v["descricao_produtos"],
        valor_total=v["valor_total"],
    )
    nota.tipos_despesa.add(despesa)

    for numero_parcela, parcela in enumerate(v["parcelas"], start=1):
        Parcela.objects.create(
            nota_fiscal=nota,
            numero_parcela=numero_parcela,
            data_vencimento=parcela["data_vencimento"],
            valor=parcela["valor"],
        )

    return ResultadoRegistro(
        nota=nota,
        fornecedor=fornecedor,
        faturado=faturado,
        despesa=despesa,
        fornecedor_criado=fornecedor_criado,
        faturado_criado=faturado_criado,
        despesa_criada=despesa_criada,
        reativados=reativados,
    )
