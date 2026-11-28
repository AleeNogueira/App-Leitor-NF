"""
Integração com o Gemini usada pelo RAG:
- ``gerar_embeddings`` -> vetores semânticos (RAG com embeddings);
- ``gerar_resposta``   -> resposta elaborada em linguagem natural a partir do
  contexto recuperado do banco de dados.
"""

from django.conf import settings
from django.utils import timezone

LOTE_EMBEDDINGS = 100  # limite de textos por requisição da API

INSTRUCOES = """
Você é o assistente financeiro do sistema "Leitor de NF", que controla notas
fiscais lançadas como contas a pagar (fornecedores, faturados, classificações
de despesa e parcelas).

Regras:
1. Responda em português do Brasil, de forma completa, clara e bem organizada.
2. Use SOMENTE as informações do CONTEXTO (trechos recuperados do banco de
   dados). Nunca invente notas, valores, datas, nomes ou documentos.
3. Se o contexto não tiver a informação pedida, diga claramente que ela não
   foi encontrada no banco de dados e sugira como reformular a pergunta.
4. Sempre que possível cite o número da nota fiscal, o fornecedor, o faturado,
   as datas e os valores envolvidos.
5. Valores em reais no formato brasileiro (ex.: R$ 1.234,56) e datas no
   formato DD/MM/AAAA. Quando somar ou comparar valores, mostre o cálculo.
6. Escreva em texto simples, sem markdown (não use *, ** ou #). Para listas,
   use linhas começando com "- ".
7. Comece com uma resposta direta e depois apresente os detalhes.
""".strip()


def _cliente():
    api_key = settings.GEMINI_API_KEY
    if not api_key:
        raise ValueError("Chave da API do Gemini não configurada (GEMINI_API_KEY).")
    from google import genai

    return genai.Client(api_key=api_key)


def gerar_embeddings(textos, tipo_tarefa):
    """
    Gera os embeddings dos textos.
    tipo_tarefa: "RETRIEVAL_DOCUMENT" (documentos) ou "RETRIEVAL_QUERY" (pergunta).
    """
    from google.genai import types

    cliente = _cliente()
    config = types.EmbedContentConfig(
        task_type=tipo_tarefa,
        output_dimensionality=settings.GEMINI_EMBEDDING_DIM,
    )
    vetores = []
    for inicio in range(0, len(textos), LOTE_EMBEDDINGS):
        resposta = cliente.models.embed_content(
            model=settings.GEMINI_EMBEDDING_MODEL,
            contents=textos[inicio : inicio + LOTE_EMBEDDINGS],
            config=config,
        )
        vetores.extend(list(e.values) for e in resposta.embeddings)
    return vetores


def montar_prompt(pergunta, documentos, modo_rotulo):
    if documentos:
        contexto = "\n\n".join(
            f"[Trecho {i} - {d.tipo}] {d.conteudo}" for i, d in enumerate(documentos, start=1)
        )
    else:
        contexto = "(nenhum trecho relevante foi encontrado no banco de dados)"
    return (
        f"Data de hoje: {timezone.localdate().strftime('%d/%m/%Y')}.\n"
        f"Método de busca utilizado: {modo_rotulo}.\n\n"
        f"CONTEXTO:\n{contexto}\n\n"
        f"PERGUNTA DO USUÁRIO:\n{pergunta}"
    )


def gerar_resposta(pergunta, documentos, modo_rotulo):
    from google.genai import types

    cliente = _cliente()
    resposta = cliente.models.generate_content(
        model=settings.GEMINI_MODEL,
        contents=montar_prompt(pergunta, documentos, modo_rotulo),
        config=types.GenerateContentConfig(system_instruction=INSTRUCOES, temperature=0.2),
    )
    texto = (resposta.text or "").strip()
    # garante texto simples caso o modelo ainda devolva markdown
    return texto.replace("**", "").replace("__", "")
