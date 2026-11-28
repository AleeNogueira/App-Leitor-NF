"""
RAG COM EMBEDDINGS - recuperação semântica.

Cada documento da base de conhecimento é convertido em um vetor (embedding)
pelo modelo de embeddings do Gemini. A pergunta também vira um vetor e os
documentos mais próximos (similaridade do cosseno) são enviados ao LLM.
Assim a busca entende o SIGNIFICADO: "conserto do trator" encontra notas de
"MANUTENÇÃO E OPERAÇÃO" mesmo sem nenhuma palavra em comum.

Os vetores ficam salvos na tabela EmbeddingDocumento e só são recalculados
quando o texto do documento muda (comparação por hash SHA-256).
"""

import hashlib
import math

from django.conf import settings
from django.db import transaction

from app.models import EmbeddingDocumento

from . import llm


def _hash(documento, modelo):
    return hashlib.sha256(f"{modelo}\n{documento.conteudo}".encode("utf-8")).hexdigest()


def cosseno(a, b):
    produto = sum(x * y for x, y in zip(a, b))
    norma = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return produto / norma if norma else 0.0


def sincronizar_indice(documentos):
    """
    Garante que todos os documentos têm embedding atualizado e remove os que
    não existem mais. Devolve ({chave: vetor}, quantidade_recalculada).
    """
    modelo = settings.GEMINI_EMBEDDING_MODEL
    salvos = {e.chave: e for e in EmbeddingDocumento.objects.all()}
    hashes = {d.chave: _hash(d, modelo) for d in documentos}

    pendentes = [
        d
        for d in documentos
        if d.chave not in salvos or salvos[d.chave].hash_texto != hashes[d.chave]
    ]
    if pendentes:
        vetores = llm.gerar_embeddings([d.conteudo for d in pendentes], "RETRIEVAL_DOCUMENT")
        with transaction.atomic():
            for documento, vetor in zip(pendentes, vetores):
                salvos[documento.chave], _ = EmbeddingDocumento.objects.update_or_create(
                    chave=documento.chave,
                    defaults={"hash_texto": hashes[documento.chave], "modelo": modelo, "vetor": vetor},
                )

    obsoletos = set(salvos) - set(hashes)
    if obsoletos:
        EmbeddingDocumento.objects.filter(chave__in=obsoletos).delete()

    return {chave: salvos[chave].vetor for chave in hashes}, len(pendentes)


def buscar(pergunta, documentos, top_k=5):
    """Devolve [(documento, similaridade)] em ordem decrescente de similaridade."""
    if not documentos:
        return []
    indice, _ = sincronizar_indice(documentos)
    vetor_pergunta = llm.gerar_embeddings([pergunta], "RETRIEVAL_QUERY")[0]

    resultados = [(d, cosseno(vetor_pergunta, indice[d.chave])) for d in documentos]
    resultados.sort(key=lambda item: item[1], reverse=True)
    minimo = settings.RAG_SIMILARIDADE_MINIMA
    return [r for r in resultados if r[1] >= minimo][:top_k]
