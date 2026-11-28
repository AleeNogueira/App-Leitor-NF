"""Tela de consulta ao banco de dados com RAG + LLM (3ª etapa)."""

from django.shortcuts import render

from .agents.agent2.consulta_rag import MODO_SEMANTICO, MODO_SIMPLES, consultar
from .agents.agent2.documentos import gerar_documentos
from .forms import ConsultaRAGForm
from .views import login_required_local

EXEMPLOS = [
    "Qual o valor total das notas fiscais lançadas?",
    "Quais parcelas estão em aberto e quando vencem?",
    "Quais notas foram emitidas para o faturado e quanto somam?",
    "Quanto foi gasto com manutenção de máquinas?",
    "Liste os fornecedores e o total de cada um.",
    "Comprei algum item para conserto do trator?",
]


@login_required_local
def consulta_rag(request):
    form = ConsultaRAGForm(request.POST or None)
    resultados = []
    if request.method == "POST" and form.is_valid():
        pergunta = form.cleaned_data["pergunta"].strip()
        modo = form.cleaned_data["modo"]
        modos = [MODO_SIMPLES, MODO_SEMANTICO] if modo == "ambos" else [modo]
        documentos = gerar_documentos()  # lido uma vez e usado pelos dois métodos
        resultados = [consultar(pergunta, m, documentos) for m in modos]

    return render(
        request,
        "app/consulta.html",
        {
            "form": form,
            "resultados": resultados,
            "exemplos": EXEMPLOS,
            "menu_ativo": "consulta",
        },
    )
