"""Testes da 3ª etapa: consulta com RAG simples e RAG com embeddings."""

import copy
from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse

from .agents.agent2 import rag_embeddings, rag_simples
from .agents.agent2.consulta_rag import MODO_SEMANTICO, MODO_SIMPLES, consultar
from .agents.agent2.documentos import Documento, gerar_documentos, moeda
from .agents.agent2.llm import montar_prompt
from .models import EmbeddingDocumento, Faturado, Fornecedor, NotaFiscal, Parcela, TipoDespesa
from .services import registrar_nota_fiscal

NOTA_MANUTENCAO = {
    "fornecedor": {"razao_social": "IGUAÇU MAQUINAS LTDA", "nome_fantasia": "", "cnpj": "11.111.111/0001-00"},
    "faturado": {"nome_completo": "BELTRANO DA SILVA", "cpf": "999.999.999-99"},
    "numero": "1234",
    "data_emissao": "2026-09-10",
    "descricao_produtos": "Peças para trator",
    "valor_total": 1500.00,
    "tipo_despesa": "Manutenção e Operação",
    "parcelas": [{"numero_parcela": 1, "data_vencimento": "2026-10-10", "valor": 1500.00}],
}
NOTA_SEMENTES = {
    "fornecedor": {"razao_social": "SEMENTES PLANALTO S.A.", "nome_fantasia": "", "cnpj": "22.222.222/0001-00"},
    "faturado": {"nome_completo": "BELTRANO DA SILVA", "cpf": "999.999.999-99"},
    "numero": "777",
    "data_emissao": "2026-09-20",
    "descricao_produtos": "Sacas de semente de soja",
    "valor_total": "18900.00",
    "tipo_despesa": "Insumos Agrícolas",
    "parcelas": [],
}

VOCABULARIO = ["manutencao", "trator", "semente", "soja", "fornecedor", "total"]


def vetor_falso(texto):
    """Embedding determinístico para os testes: contagem de palavras do vocabulário."""
    texto = rag_simples.normalizar(texto)
    # "conserto" vira sinônimo de manutenção (simula a semântica do modelo real)
    texto = texto.replace("conserto", "manutencao")
    return [float(texto.count(p)) + 0.01 for p in VOCABULARIO]


def embeddings_falsos(textos, tipo_tarefa):
    return [vetor_falso(t) for t in textos]


class BaseRAGTests(TestCase):
    def setUp(self):
        registrar_nota_fiscal(copy.deepcopy(NOTA_MANUTENCAO))
        registrar_nota_fiscal(copy.deepcopy(NOTA_SEMENTES))


class DocumentosTests(BaseRAGTests):
    def test_gera_documentos_de_notas_cadastros_e_resumo(self):
        tipos = [d.tipo for d in gerar_documentos()]

        self.assertEqual(tipos.count("NOTA"), 2)
        self.assertEqual(tipos.count("FORNECEDOR"), 2)
        self.assertEqual(tipos.count("FATURADO"), 1)
        self.assertEqual(tipos.count("DESPESA"), 2)
        self.assertEqual(tipos.count("RESUMO"), 1)

    def test_documento_da_nota_tem_os_dados_principais(self):
        nota = next(d for d in gerar_documentos() if d.tipo == "NOTA" and "1234" in d.titulo)

        for trecho in ("IGUAÇU MAQUINAS LTDA", "11.111.111/0001-00", "BELTRANO DA SILVA",
                       "MANUTENÇÃO E OPERAÇÃO", "R$ 1.500,00", "10/10/2026", "EM ABERTO"):
            self.assertIn(trecho, nota.texto)

    def test_resumo_soma_valores_e_parcelas_em_aberto(self):
        resumo = next(d for d in gerar_documentos() if d.tipo == "RESUMO")

        self.assertIn("Total de notas fiscais lançadas: 2", resumo.texto)
        self.assertIn("R$ 20.400,00", resumo.texto)

    def test_parcela_paga_nao_entra_no_valor_em_aberto(self):
        Parcela.objects.update(pago=True)
        resumo = next(d for d in gerar_documentos() if d.tipo == "RESUMO")

        self.assertIn("Total de parcelas em aberto (contas a pagar): R$ 0,00", resumo.texto)

    def test_banco_vazio_nao_gera_documentos(self):
        NotaFiscal.objects.all().delete()
        for modelo in (Fornecedor, Faturado, TipoDespesa):
            modelo.objects.all().delete()

        self.assertEqual(gerar_documentos(), [])

    def test_formato_moeda(self):
        self.assertEqual(moeda("1234567.8"), "R$ 1.234.567,80")


class RagSimplesTests(BaseRAGTests):
    def test_tokenizacao_remove_acentos_stopwords_e_plural(self):
        self.assertEqual(rag_simples.tokenizar("Quais as Manutenções do trator?"), ["manutencao", "trator"])

    def test_cnpj_com_ou_sem_pontuacao_gera_o_mesmo_termo(self):
        self.assertEqual(rag_simples.tokenizar("11.111.111/0001-00"), rag_simples.tokenizar("11111111000100"))

    def test_busca_por_palavra_chave_ranqueia_a_nota_certa(self):
        achados = rag_simples.buscar("peças para o trator", gerar_documentos(), top_k=3)

        self.assertTrue(achados)
        self.assertIn("1234", achados[0][0].titulo)

    def test_sem_palavra_em_comum_nao_recupera_nada(self):
        # limitação esperada da busca léxica: não entende sinônimos
        self.assertEqual(rag_simples.buscar("conserto", gerar_documentos()), [])


@override_settings(GEMINI_EMBEDDING_MODEL="modelo-teste", RAG_SIMILARIDADE_MINIMA=0.0)
@mock.patch("app.agents.agent2.llm.gerar_embeddings", side_effect=embeddings_falsos)
class RagEmbeddingsTests(BaseRAGTests):
    def test_cosseno(self, _):
        self.assertAlmostEqual(rag_embeddings.cosseno([1, 0], [1, 0]), 1.0)
        self.assertAlmostEqual(rag_embeddings.cosseno([1, 0], [0, 1]), 0.0)
        self.assertEqual(rag_embeddings.cosseno([0, 0], [1, 1]), 0.0)

    def test_busca_semantica_encontra_sinonimo(self, _):
        achados = rag_embeddings.buscar("conserto", gerar_documentos(), top_k=1)

        self.assertIn("MANUTENÇÃO", achados[0][0].texto)

    def test_indice_e_salvo_e_reaproveitado(self, gerar):
        docs = gerar_documentos()
        _, recalculados = rag_embeddings.sincronizar_indice(docs)
        self.assertEqual(recalculados, len(docs))
        self.assertEqual(EmbeddingDocumento.objects.count(), len(docs))

        gerar.reset_mock()
        _, recalculados = rag_embeddings.sincronizar_indice(docs)
        self.assertEqual(recalculados, 0)
        gerar.assert_not_called()

    def test_documento_alterado_e_reindexado_e_removido_sai_do_indice(self, _):
        docs = gerar_documentos()
        rag_embeddings.sincronizar_indice(docs)

        alterado = Documento(docs[0].chave, docs[0].tipo, docs[0].titulo, docs[0].texto + " novo")
        _, recalculados = rag_embeddings.sincronizar_indice([alterado])

        self.assertEqual(recalculados, 1)
        self.assertEqual(list(EmbeddingDocumento.objects.values_list("chave", flat=True)), [alterado.chave])


@override_settings(GEMINI_EMBEDDING_MODEL="modelo-teste", RAG_TOP_K=3)
@mock.patch("app.agents.agent2.llm.gerar_embeddings", side_effect=embeddings_falsos)
@mock.patch("app.agents.agent2.llm.gerar_resposta", return_value="Resposta elaborada.")
class ConsultaRAGTests(BaseRAGTests):
    def test_consulta_simples_envia_contexto_ao_llm(self, gerar_resposta, _):
        resultado = consultar("peças do trator", MODO_SIMPLES)

        self.assertEqual(resultado.resposta, "Resposta elaborada.")
        self.assertFalse(resultado.erro)
        documentos_enviados = gerar_resposta.call_args.args[1]
        self.assertTrue(any("1234" in d.titulo for d in documentos_enviados))

    def test_consulta_semantica(self, gerar_resposta, _):
        resultado = consultar("conserto", MODO_SEMANTICO)

        self.assertEqual(len(resultado.trechos), 3)
        self.assertIn("MANUTENÇÃO", resultado.trechos[0]["documento"].texto)

    def test_erro_do_llm_e_devolvido_sem_quebrar(self, gerar_resposta, _):
        gerar_resposta.side_effect = ValueError("Chave da API do Gemini não configurada")

        resultado = consultar("trator", MODO_SIMPLES)

        self.assertIn("Chave da API do Gemini não configurada", resultado.erro)

    def test_modo_invalido(self, *_):
        with self.assertRaises(ValueError):
            consultar("trator", "outro")


class PromptTests(TestCase):
    def test_prompt_contem_contexto_e_pergunta(self):
        doc = Documento("nota:1", "NOTA", "Nota fiscal 1", "Valor total R$ 10,00")
        prompt = montar_prompt("Qual o valor?", [doc], "RAG Simples")

        self.assertIn("[Trecho 1 - NOTA] Nota fiscal 1", prompt)
        self.assertIn("PERGUNTA DO USUÁRIO:\nQual o valor?", prompt)

    def test_prompt_sem_contexto_avisa_o_llm(self):
        self.assertIn("nenhum trecho relevante", montar_prompt("x", [], "RAG Simples"))


@override_settings(GEMINI_EMBEDDING_MODEL="modelo-teste")
@mock.patch("app.agents.agent2.llm.gerar_embeddings", side_effect=embeddings_falsos)
@mock.patch("app.agents.agent2.llm.gerar_resposta", return_value="O total gasto foi R$ 1.500,00.")
class TelaConsultaTests(BaseRAGTests):
    def _login(self):
        self.client.post(reverse("login"), {"username": "admin", "password": "admin"})

    def test_exige_login(self, *_):
        response = self.client.get(reverse("consulta_rag"))

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response.url)

    def test_tela_exibe_formulario(self, *_):
        self._login()
        response = self.client.get(reverse("consulta_rag"))

        self.assertContains(response, "Consulta Inteligente ao Banco de Dados")
        self.assertContains(response, 'name="pergunta"')

    def test_pergunta_simples_mostra_resposta_e_contexto(self, *_):
        self._login()
        response = self.client.post(reverse("consulta_rag"), {"pergunta": "gasto com trator", "modo": "simples"})

        self.assertContains(response, "O total gasto foi R$ 1.500,00.")
        self.assertContains(response, "RAG Simples (busca por palavras-chave)")
        self.assertContains(response, "Nota fiscal 1234")

    def test_comparar_mostra_os_dois_metodos(self, gerar_resposta, _):
        self._login()
        response = self.client.post(reverse("consulta_rag"), {"pergunta": "trator", "modo": "ambos"})

        self.assertContains(response, "RAG Simples (busca por palavras-chave)")
        self.assertContains(response, "RAG Semântico (busca por embeddings)")
        self.assertEqual(gerar_resposta.call_count, 2)

    def test_pergunta_vazia_nao_consulta(self, gerar_resposta, _):
        self._login()
        self.client.post(reverse("consulta_rag"), {"pergunta": "", "modo": "simples"})

        gerar_resposta.assert_not_called()
