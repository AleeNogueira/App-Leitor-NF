"""
RAG SIMPLES - recuperação por palavras-chave (busca léxica).

A pergunta e os documentos são normalizados (minúsculas, sem acento, sem
stopwords, com um "radical" simples para singular/plural) e os documentos são
ranqueados com BM25: quanto mais termos raros da pergunta aparecem no
documento, maior a pontuação. Só termos que aparecem literalmente são
encontrados - não há entendimento de sinônimos (essa é a diferença para o
RAG semântico com embeddings).
"""

import math
import re
import unicodedata
from collections import Counter

STOPWORDS = {
    "a", "ao", "aos", "as", "ate", "com", "como", "da", "das", "de", "do", "dos",
    "e", "ela", "ele", "em", "entre", "era", "essa", "esse", "esta", "este", "eu",
    "foi", "ha", "isso", "ja", "la", "mais", "mas", "me", "meu", "minha", "na",
    "nas", "no", "nos", "o", "os", "ou", "para", "pela", "pelas", "pelo", "pelos",
    "por", "pra", "qual", "quais", "quando", "quanto", "quantos", "quantas",
    "quanta", "que", "quem", "se", "sao", "ser", "seu", "sua", "tem", "tenho",
    "um", "uma", "umas", "uns", "existe", "existem", "foram", "sobre", "me",
    "mostre", "liste", "informe", "diga", "todos", "todas", "algum", "alguma",
    "possui", "esta", "estao", "onde", "porque", "voce", "fale",
}

# (sufixo, substituto) - redução simples de plural para o português.
_SUFIXOS = (
    ("coes", "cao"), ("soes", "sao"), ("oes", "ao"), ("aes", "ao"),
    ("ais", "al"), ("eis", "el"), ("res", "r"), ("zes", "z"), ("ns", "m"), ("s", ""),
)

K1 = 1.5
B = 0.75


def normalizar(texto):
    """'Manutenção' -> 'manutencao'."""
    sem_acento = unicodedata.normalize("NFKD", texto or "")
    sem_acento = "".join(c for c in sem_acento if not unicodedata.combining(c))
    return sem_acento.lower()


def _radical(termo):
    if termo.isdigit() or len(termo) <= 3:
        return termo
    for sufixo, substituto in _SUFIXOS:
        if termo.endswith(sufixo) and len(termo) - len(sufixo) >= 3:
            return termo[: -len(sufixo)] + substituto
    return termo


def tokenizar(texto):
    texto = normalizar(texto)
    # junta números com pontuação (CNPJ, CPF, datas, valores): 11.111.111/0001-00 -> 11111111000100
    texto = re.sub(r"(?<=\d)[./,-](?=\d)", "", texto)
    termos = re.findall(r"[a-z0-9]+", texto)
    return [_radical(t) for t in termos if t not in STOPWORDS and (len(t) > 1 or t.isdigit())]


def buscar(pergunta, documentos, top_k=5):
    """Devolve [(documento, pontuação BM25)] em ordem decrescente, só com pontuação > 0."""
    termos_pergunta = set(tokenizar(pergunta))
    if not termos_pergunta or not documentos:
        return []

    tokens_docs = [tokenizar(d.conteudo) for d in documentos]
    total_docs = len(documentos)
    media_tamanho = sum(len(t) for t in tokens_docs) / total_docs or 1
    frequencia_docs = Counter(termo for tokens in tokens_docs for termo in set(tokens))

    resultados = []
    for documento, tokens in zip(documentos, tokens_docs):
        contagem = Counter(tokens)
        pontuacao = 0.0
        for termo in termos_pergunta:
            tf = contagem.get(termo, 0)
            if not tf:
                continue
            df = frequencia_docs[termo]
            idf = math.log(1 + (total_docs - df + 0.5) / (df + 0.5))
            pontuacao += idf * (tf * (K1 + 1)) / (
                tf + K1 * (1 - B + B * len(tokens) / media_tamanho)
            )
        if pontuacao > 0:
            resultados.append((documento, pontuacao))

    resultados.sort(key=lambda item: item[1], reverse=True)
    return resultados[:top_k]
