"""
Agente de consulta (3ª etapa): pergunta em linguagem natural -> recuperação
(RAG simples ou RAG com embeddings) -> resposta elaborada pelo LLM (Gemini).
"""

import time
from dataclasses import dataclass, field

from django.conf import settings

from . import llm, rag_embeddings, rag_simples
from .documentos import gerar_documentos

MODO_SIMPLES = "simples"
MODO_SEMANTICO = "semantico"

MODOS = {
    MODO_SIMPLES: "RAG Simples (busca por palavras-chave)",
    MODO_SEMANTICO: "RAG Semântico (busca por embeddings)",
}

ROTULO_PONTUACAO = {MODO_SIMPLES: "Pontuação BM25", MODO_SEMANTICO: "Similaridade"}


@dataclass
class ResultadoConsulta:
    modo: str
    modo_rotulo: str
    pergunta: str
    resposta: str = ""
    trechos: list = field(default_factory=list)
    total_documentos: int = 0
    tempo_ms: int = 0
    erro: str = ""

    @property
    def rotulo_pontuacao(self):
        return ROTULO_PONTUACAO.get(self.modo, "Pontuação")


def consultar(pergunta, modo, documentos=None):
    """Executa a consulta RAG completa. Erros são devolvidos em ``resultado.erro``."""
    if modo not in MODOS:
        raise ValueError(f"Modo de consulta inválido: {modo}")

    resultado = ResultadoConsulta(modo=modo, modo_rotulo=MODOS[modo], pergunta=pergunta)
    inicio = time.perf_counter()
    try:
        if documentos is None:
            documentos = gerar_documentos()
        resultado.total_documentos = len(documentos)

        if not documentos:
            resultado.resposta = (
                "O banco de dados ainda não possui notas fiscais ou cadastros. "
                "Lance uma nota fiscal pela tela \"Lançar Nota Fiscal\" e tente novamente."
            )
            return resultado

        top_k = settings.RAG_TOP_K
        if modo == MODO_SIMPLES:
            achados = rag_simples.buscar(pergunta, documentos, top_k)
        else:
            achados = rag_embeddings.buscar(pergunta, documentos, top_k)

        resultado.trechos = [
            {"documento": doc, "pontuacao": round(pontuacao, 4)} for doc, pontuacao in achados
        ]
        resultado.resposta = llm.gerar_resposta(
            pergunta, [doc for doc, _ in achados], MODOS[modo]
        )
    except Exception as erro:  # mostrado na tela, sem derrubar a página
        resultado.erro = f"Não foi possível concluir a consulta: {erro}"
    finally:
        resultado.tempo_ms = int((time.perf_counter() - inicio) * 1000)
    return resultado
