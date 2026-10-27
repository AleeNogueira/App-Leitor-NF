"""
Telas "Manter ..." (Fornecedor, Faturado, Tipo de Despesa).

Seguem a recomendação de layout do projeto:
 a. a tabela de registros começa vazia;
 b. os dados são carregados pela Busca ou pelo botão TODOS;
 c. TODOS carrega apenas registros com status = ATIVO;
 d. as colunas da tabela são ordenáveis (clique no cabeçalho);
 e. a busca aceita mais de um termo (todos os termos precisam ser encontrados);
 f. duas ações na tabela: Editar / Excluir (lógico);
 g. no CREATE o campo STATUS (oculto) é ATIVO;
 h. no UPDATE o campo STATUS (oculto) é mantido;
 i. no DELETE o STATUS passa a INATIVO (e é possível REATIVAR).

Uma única implementação atende os três cadastros, configurados em CADASTROS.
"""

from dataclasses import dataclass
from urllib.parse import urlencode

from django.contrib import messages
from django.db.models import Q
from django.http import Http404, QueryDict
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .forms import FaturadoForm, FornecedorForm, TipoDespesaForm
from .models import (
    STATUS_ATIVO,
    STATUS_INATIVO,
    Faturado,
    Fornecedor,
    TipoDespesa,
)
from .views import login_required_local


@dataclass(frozen=True)
class Cadastro:
    slug: str
    model: type
    form_class: type
    singular: str
    plural: str
    colunas: tuple  # ((campo, rótulo), ...) - todas ordenáveis
    campos_busca: tuple
    placeholder: str


CADASTROS = {
    c.slug: c
    for c in (
        Cadastro(
            slug="fornecedores",
            model=Fornecedor,
            form_class=FornecedorForm,
            singular="Fornecedor",
            plural="Fornecedores",
            colunas=(
                ("id", "ID"),
                ("razao_social", "Razão Social"),
                ("nome_fantasia", "Nome Fantasia"),
                ("cnpj", "CNPJ"),
                ("status", "Status"),
            ),
            campos_busca=("razao_social", "nome_fantasia", "cnpj"),
            placeholder="Buscar por razão social, nome fantasia ou CNPJ...",
        ),
        Cadastro(
            slug="faturados",
            model=Faturado,
            form_class=FaturadoForm,
            singular="Faturado",
            plural="Faturados",
            colunas=(
                ("id", "ID"),
                ("nome_completo", "Nome Completo"),
                ("cpf", "CPF"),
                ("status", "Status"),
            ),
            campos_busca=("nome_completo", "cpf"),
            placeholder="Buscar por nome ou CPF...",
        ),
        Cadastro(
            slug="tipos-despesa",
            model=TipoDespesa,
            form_class=TipoDespesaForm,
            singular="Tipo de Despesa",
            plural="Tipos de Despesa",
            colunas=(
                ("id", "ID"),
                ("nome", "Classificação de Despesa"),
                ("status", "Status"),
            ),
            campos_busca=("nome",),
            placeholder="Buscar por classificação de despesa...",
        ),
    )
}

# Parâmetros da tela de lista que são preservados ao ir para o formulário/voltar.
PARAMS_LISTA = ("q", "todos", "ordem", "dir")


def _cadastro(slug):
    cadastro = CADASTROS.get(slug)
    if cadastro is None:
        raise Http404("Cadastro não encontrado.")
    return cadastro


def _params_lista(dados):
    """Filtra apenas os parâmetros conhecidos da lista (evita parâmetros arbitrários)."""
    return {chave: dados[chave] for chave in PARAMS_LISTA if dados.get(chave)}


def _url_lista(slug, params=None):
    url = reverse("cadastro_lista", args=[slug])
    if params:
        url += "?" + urlencode(params)
    return url


def _filtrar(cadastro, queryset, termo):
    """Cada palavra digitada precisa aparecer em ao menos um dos campos de busca."""
    for palavra in termo.split():
        condicao = Q()
        for campo in cadastro.campos_busca:
            condicao |= Q(**{f"{campo}__icontains": palavra})
        queryset = queryset.filter(condicao)
    return queryset


@login_required_local
def cadastro_lista(request, slug):
    cadastro = _cadastro(slug)

    q = request.GET.get("q", "").strip()
    todos = request.GET.get("todos") == "1"
    ordem = request.GET.get("ordem", "")
    sentido = "desc" if request.GET.get("dir") == "desc" else "asc"
    if ordem not in [campo for campo, _ in cadastro.colunas]:
        ordem = ""

    # a. a tabela só é carregada pela Busca ou pelo botão TODOS
    consultado = bool(q) or todos
    registros = []
    if consultado:
        queryset = cadastro.model.objects.all()
        if q:
            # a busca encontra ativos e inativos (permite localizar e reativar)
            queryset = _filtrar(cadastro, queryset, q)
        else:
            # c. TODOS carrega somente status = ATIVO
            queryset = queryset.filter(status=STATUS_ATIVO)
        if ordem:
            queryset = queryset.order_by(f"-{ordem}" if sentido == "desc" else ordem, "pk")
        registros = list(queryset)

    # d. cabeçalhos ordenáveis (mantêm a busca atual)
    base = {"q": q} if q else ({"todos": "1"} if todos else {})
    cabecalhos = []
    for campo, rotulo in cadastro.colunas:
        proximo = "desc" if (ordem == campo and sentido == "asc") else "asc"
        cabecalhos.append(
            {
                "rotulo": rotulo,
                "url": "?" + urlencode({**base, "ordem": campo, "dir": proximo}),
                "seta": ("up" if sentido == "asc" else "down") if ordem == campo else "",
            }
        )

    linhas = [
        {
            "obj": registro,
            "inativo": registro.status == STATUS_INATIVO,
            "celulas": [
                {"campo": campo, "valor": getattr(registro, campo)}
                for campo, _ in cadastro.colunas
            ],
        }
        for registro in registros
    ]

    return render(
        request,
        "app/cadastro_lista.html",
        {
            "cfg": cadastro,
            "slug": slug,
            "menu_ativo": slug,
            "q": q,
            "consultado": consultado,
            "cabecalhos": cabecalhos,
            "linhas": linhas,
            "querystring": urlencode(_params_lista(request.GET)),
        },
    )


@login_required_local
def cadastro_form(request, slug, pk=None):
    """Tela de CREATE (sem pk) e UPDATE (com pk)."""
    cadastro = _cadastro(slug)
    instancia = get_object_or_404(cadastro.model, pk=pk) if pk is not None else None
    params = _params_lista(request.GET)

    if request.method == "POST":
        form = cadastro.form_class(request.POST, instance=instancia)
        if form.is_valid():
            form.save()
            if instancia is None:
                messages.success(request, f"{cadastro.singular} cadastrado com sucesso.")
            else:
                messages.success(request, f"{cadastro.singular} atualizado com sucesso.")
            # sem busca anterior (ex.: após inserir), mostra os registros ATIVOS
            return redirect(_url_lista(slug, params or {"todos": "1"}))
    else:
        form = cadastro.form_class(instance=instancia)

    return render(
        request,
        "app/cadastro_form.html",
        {
            "cfg": cadastro,
            "slug": slug,
            "menu_ativo": slug,
            "form": form,
            "editando": instancia is not None,
            "querystring": urlencode(params),
        },
    )


def _alterar_status(request, slug, pk, novo_status, mensagem):
    cadastro = _cadastro(slug)
    registro = get_object_or_404(cadastro.model, pk=pk)
    registro.status = novo_status
    registro.save(update_fields=["status"])
    messages.success(request, mensagem.format(cadastro.singular))
    # volta para a mesma busca/ordenação em que o usuário estava
    voltar = QueryDict(request.POST.get("voltar", "")).dict()
    return redirect(_url_lista(slug, _params_lista(voltar)))


@login_required_local
@require_POST
def cadastro_inativar(request, slug, pk):
    """DELETE lógico: o registro não é apagado, apenas passa a INATIVO."""
    return _alterar_status(request, slug, pk, STATUS_INATIVO, "{} inativado com sucesso.")


@login_required_local
@require_POST
def cadastro_reativar(request, slug, pk):
    return _alterar_status(request, slug, pk, STATUS_ATIVO, "{} reativado com sucesso.")
