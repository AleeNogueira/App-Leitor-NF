import json
from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.hashers import check_password
from django.db import IntegrityError
from django.http import HttpResponseNotAllowed
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .forms import LoginForm, UploadNotaFiscalForm
from .agents.agent1.manipulacao_dados import extrair_dados_nota_fiscal
from .services import (
    RegistroInvalidoError,
    consultar_existencia,
    registrar_nota_fiscal,
)

# Chave da sessão onde ficam os dados extraídos aguardando confirmação do lançamento.
SESSION_DADOS_PENDENTES = "dados_nota_fiscal_pendentes"


def login_required_local(view_func):
    @wraps(view_func)
    def wrapped_view(request, *args, **kwargs):
        if not request.session.get("local_user_authenticated"):
            return redirect(f"{reverse('login')}?next={request.get_full_path()}")
        return view_func(request, *args, **kwargs)

    return wrapped_view


def login_view(request):
    if request.session.get("local_user_authenticated"):
        return redirect("upload_nota_fiscal")

    form = LoginForm(request.POST or None)
    erro = None
    if request.method == "POST" and form.is_valid():
        credentials_path = settings.BASE_DIR / "local_credentials.json"
        try:
            with credentials_path.open(encoding="utf-8") as credentials_file:
                credentials = json.load(credentials_file)
        except (OSError, json.JSONDecodeError):
            credentials = {}

        username = form.cleaned_data["username"]
        password_hash = credentials.get("password_hash", "")
        if username == credentials.get("username") and password_hash and check_password(
            form.cleaned_data["password"], password_hash
        ):
            request.session.cycle_key()
            request.session["local_user_authenticated"] = True
            request.session["local_username"] = username
            next_url = request.POST.get("next") or request.GET.get("next")
            if next_url and url_has_allowed_host_and_scheme(
                next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
            ):
                return redirect(next_url)
            return redirect("upload_nota_fiscal")

        erro = "Usuário ou senha inválidos."

    return render(request, "app/login.html", {"form": form, "erro": erro})


def logout_view(request):
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    request.session.flush()
    return redirect("login")


def _render_upload(request, form, dados=None, erro=None):
    """Renderiza a tela de upload; se houver dados, inclui a consulta ao banco."""
    contexto = {
        "form": form,
        "dados": dados,
        "dados_json": None,
        "consulta": None,
        "erro": erro,
        "menu_ativo": "upload",
    }
    if dados:
        contexto["dados_json"] = json.dumps(dados, ensure_ascii=False, indent=2)
        contexto["consulta"] = consultar_existencia(dados)
    return render(request, "app/upload.html", contexto)


@login_required_local
def upload_nota_fiscal(request):
    """Extrai os dados da NF (1ª etapa) e consulta no banco o que já existe (2ª etapa)."""
    dados_extraidos = None
    erro = None

    if request.method == "POST":
        form = UploadNotaFiscalForm(request.POST, request.FILES)
        if form.is_valid():
            arquivo = form.cleaned_data["arquivo"]
            try:
                dados_extraidos = extrair_dados_nota_fiscal(arquivo)
                if not isinstance(dados_extraidos, dict):
                    raise ValueError("Resposta fora do formato esperado.")
            except (json.JSONDecodeError, ValueError):
                dados_extraidos = None
                erro = "Não foi possível interpretar a resposta do Gemini. Tente novamente."
            except Exception as e:
                dados_extraidos = None
                erro = f"Erro ao processar o arquivo: {e}"
    else:
        form = UploadNotaFiscalForm()

    # Guarda os dados no servidor (sessão) para o lançamento só usar o que foi
    # realmente extraído, sem confiar em campos reenviados pelo navegador.
    if dados_extraidos:
        request.session[SESSION_DADOS_PENDENTES] = dados_extraidos
    else:
        request.session.pop(SESSION_DADOS_PENDENTES, None)

    return _render_upload(request, form, dados_extraidos, erro)


@login_required_local
@require_POST
def confirmar_nota_fiscal(request):
    """
    Após a consulta: cria fornecedor/faturado/despesa (se for o caso), cria o
    registro do movimento com sua parcela e informa que foi lançado com sucesso.
    """
    dados = request.session.get(SESSION_DADOS_PENDENTES)
    if not dados:
        messages.error(
            request,
            "Não há dados extraídos para lançar. Envie a nota fiscal novamente.",
        )
        return redirect("upload_nota_fiscal")

    try:
        resultado = registrar_nota_fiscal(dados)
    except RegistroInvalidoError as e:
        return _render_upload(request, UploadNotaFiscalForm(), dados, str(e))
    except IntegrityError:
        return _render_upload(
            request,
            UploadNotaFiscalForm(),
            dados,
            "Não foi possível gravar o registro (dados duplicados ou inconsistentes).",
        )

    request.session.pop(SESSION_DADOS_PENDENTES, None)

    messages.success(
        request,
        f"Registro lançado com sucesso! Nota fiscal {resultado.nota.numero} "
        f"(ID: {resultado.nota.pk}) - {resultado.nota.quantidade_parcelas} parcela(s).",
    )
    for rotulo, objeto, criado in (
        ("Fornecedor", resultado.fornecedor, resultado.fornecedor_criado),
        ("Faturado", resultado.faturado, resultado.faturado_criado),
        ("Despesa", resultado.despesa, resultado.despesa_criada),
    ):
        situacao = "criado" if criado else "já existente"
        messages.info(request, f"{rotulo} {situacao}: {objeto} (ID: {objeto.pk})")
    for rotulo in resultado.reativados:
        messages.warning(request, f"{rotulo} estava INATIVO e foi reativado.")

    return redirect("upload_nota_fiscal")
