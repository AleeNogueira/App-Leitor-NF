from django.test import TestCase
from django.urls import reverse


class LocalLoginTests(TestCase):
	def test_upload_redirects_to_login_when_unauthenticated(self):
		response = self.client.get(reverse("upload_nota_fiscal"))

		self.assertRedirects(response, f"{reverse('login')}?next={reverse('upload_nota_fiscal')}")

	def test_admin_credentials_start_session(self):
		response = self.client.post(
			reverse("login"),
			{"username": "admin", "password": "admin"},
		)

		self.assertRedirects(response, reverse("upload_nota_fiscal"))
		self.assertTrue(self.client.session["local_user_authenticated"])

	def test_login_returns_to_safe_next_url(self):
		next_url = reverse("upload_nota_fiscal_alias")
		response = self.client.post(
			f"{reverse('login')}?next={next_url}",
			{"username": "admin", "password": "admin", "next": next_url},
		)

		self.assertRedirects(response, next_url)

	def test_invalid_credentials_are_rejected(self):
		response = self.client.post(
			reverse("login"),
			{"username": "admin", "password": "wrong"},
		)

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, "Usuário ou senha inválidos.")

	def test_logout_clears_session(self):
		self.client.post(reverse("login"), {"username": "admin", "password": "admin"})

		response = self.client.post(reverse("logout"))

		self.assertRedirects(response, reverse("login"))
		self.assertNotIn("local_user_authenticated", self.client.session)


# ---------------------------------------------------------------------------
# 2ª etapa: consulta no banco e lançamento da nota fiscal
# ---------------------------------------------------------------------------
import copy
from datetime import date
from decimal import Decimal
from unittest import mock

from django.contrib.messages import get_messages
from django.core.files.uploadedfile import SimpleUploadedFile

from .models import Faturado, Fornecedor, NotaFiscal, Parcela, TipoDespesa
from .services import (
    RegistroInvalidoError,
    consultar_existencia,
    registrar_nota_fiscal,
)

DADOS_NF = {
    "fornecedor": {
        "razao_social": "IGUAÇU MAQUINAS LTDA",
        "nome_fantasia": "",
        "cnpj": "11.111.111/0001-00",
    },
    "faturado": {"nome_completo": "BELTRANO DA SILVA", "cpf": "999.999.999-99"},
    "numero": "1234",
    "data_emissao": "2026-09-10",
    "descricao_produtos": "Peças para trator",
    "valor_total": 1500.00,
    "tipo_despesa": "Manutenção e Operação",
    "parcelas": [{"numero_parcela": 1, "data_vencimento": "2026-10-10", "valor": 1500.00}],
}


def _dados():
    return copy.deepcopy(DADOS_NF)


def _por_chave(consulta):
    return {item["chave"]: item for item in consulta}


class ConsultaExistenciaTests(TestCase):
    def test_nada_existe(self):
        itens = _por_chave(consultar_existencia(_dados()))

        for chave in ("fornecedor", "faturado", "despesa"):
            self.assertFalse(itens[chave]["existe"])
            self.assertIsNone(itens[chave]["id"])

    def test_retorna_id_quando_existe(self):
        fornecedor = Fornecedor.objects.create(
            razao_social="IGUAÇU MAQUINAS LTDA", cnpj="11.111.111/0001-00"
        )
        faturado = Faturado.objects.create(nome_completo="BELTRANO DA SILVA", cpf="999.999.999-99")
        despesa = TipoDespesa.objects.create(nome="MANUTENÇÃO E OPERAÇÃO")

        itens = _por_chave(consultar_existencia(_dados()))

        self.assertEqual(itens["fornecedor"]["id"], fornecedor.pk)
        self.assertEqual(itens["faturado"]["id"], faturado.pk)
        self.assertEqual(itens["despesa"]["id"], despesa.pk)
        self.assertTrue(all(item["existe"] for item in itens.values()))

    def test_documento_sem_pontuacao_encontra_cadastro_formatado(self):
        fornecedor = Fornecedor.objects.create(
            razao_social="IGUAÇU MAQUINAS LTDA", cnpj="11.111.111/0001-00"
        )
        dados = _dados()
        dados["fornecedor"]["cnpj"] = "11111111000100"

        itens = _por_chave(consultar_existencia(dados))

        self.assertEqual(itens["fornecedor"]["id"], fornecedor.pk)


class RegistrarNotaFiscalTests(TestCase):
    def test_cria_tudo_quando_nada_existe(self):
        resultado = registrar_nota_fiscal(_dados())

        self.assertTrue(resultado.fornecedor_criado)
        self.assertTrue(resultado.faturado_criado)
        self.assertTrue(resultado.despesa_criada)
        nota = resultado.nota
        self.assertEqual(nota.numero, "1234")
        self.assertEqual(nota.valor_total, Decimal("1500.00"))
        self.assertEqual(list(nota.tipos_despesa.values_list("nome", flat=True)), ["MANUTENÇÃO E OPERAÇÃO"])
        self.assertEqual(nota.parcelas.count(), 1)
        self.assertEqual(nota.parcelas.first().data_vencimento, date(2026, 10, 10))

    def test_reutiliza_cadastros_existentes(self):
        Fornecedor.objects.create(razao_social="IGUAÇU MAQUINAS LTDA", cnpj="11.111.111/0001-00")
        Faturado.objects.create(nome_completo="BELTRANO DA SILVA", cpf="999.999.999-99")
        TipoDespesa.objects.create(nome="MANUTENÇÃO E OPERAÇÃO")

        resultado = registrar_nota_fiscal(_dados())

        self.assertFalse(resultado.fornecedor_criado)
        self.assertFalse(resultado.faturado_criado)
        self.assertFalse(resultado.despesa_criada)
        self.assertEqual(Fornecedor.objects.count(), 1)
        self.assertEqual(Faturado.objects.count(), 1)
        self.assertEqual(TipoDespesa.objects.count(), 1)

    def test_sem_parcelas_cria_parcela_unica(self):
        dados = _dados()
        dados["parcelas"] = []

        nota = registrar_nota_fiscal(dados).nota

        parcela = nota.parcelas.get()
        self.assertEqual(parcela.numero_parcela, 1)
        self.assertEqual(parcela.valor, nota.valor_total)
        self.assertEqual(parcela.data_vencimento, nota.data_emissao)

    def test_varias_parcelas_com_vencimentos_distintos(self):
        dados = _dados()
        dados["parcelas"] = [
            {"numero_parcela": 1, "data_vencimento": "2026-10-10", "valor": 750},
            {"numero_parcela": 2, "data_vencimento": "2026-11-10", "valor": 750},
        ]

        nota = registrar_nota_fiscal(dados).nota

        self.assertEqual(
            list(nota.parcelas.values_list("data_vencimento", flat=True)),
            [date(2026, 10, 10), date(2026, 11, 10)],
        )

    def test_nota_duplicada_e_recusada_sem_criar_nada_novo(self):
        registrar_nota_fiscal(_dados())

        with self.assertRaises(RegistroInvalidoError):
            registrar_nota_fiscal(_dados())

        self.assertEqual(NotaFiscal.objects.count(), 1)
        self.assertEqual(Parcela.objects.count(), 1)

    def test_dados_incompletos_nao_gravam_nada(self):
        dados = _dados()
        dados["fornecedor"]["cnpj"] = ""

        with self.assertRaises(RegistroInvalidoError):
            registrar_nota_fiscal(dados)

        self.assertEqual(Fornecedor.objects.count(), 0)
        self.assertEqual(NotaFiscal.objects.count(), 0)

    def test_data_invalida_faz_rollback_dos_cadastros(self):
        dados = _dados()
        dados["parcelas"][0]["data_vencimento"] = "31/02/2026"

        with self.assertRaises(RegistroInvalidoError):
            registrar_nota_fiscal(dados)

        self.assertEqual(Fornecedor.objects.count(), 0)
        self.assertEqual(Faturado.objects.count(), 0)
        self.assertEqual(TipoDespesa.objects.count(), 0)


class FluxoTelaTests(TestCase):
    def setUp(self):
        self.client.post(reverse("login"), {"username": "admin", "password": "admin"})

    def _enviar_arquivo(self):
        arquivo = SimpleUploadedFile("nf.pdf", b"%PDF-1.4 teste", content_type="application/pdf")
        with mock.patch("app.views.extrair_dados_nota_fiscal", return_value=_dados()):
            return self.client.post(reverse("upload_nota_fiscal"), {"arquivo": arquivo})

    def test_upload_mostra_resultado_da_consulta(self):
        response = self._enviar_arquivo()

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "NÃO EXISTE")
        self.assertContains(response, "CONFIRMAR E LANÇAR REGISTRO")
        # a consulta apenas informa: nada é gravado antes da confirmação
        self.assertEqual(NotaFiscal.objects.count(), 0)

    def test_upload_mostra_id_quando_cadastro_existe(self):
        faturado = Faturado.objects.create(nome_completo="BELTRANO DA SILVA", cpf="999.999.999-99")

        response = self._enviar_arquivo()

        self.assertContains(response, f"EXISTE – ID: {faturado.pk}")

    def test_confirmar_lanca_registro_e_informa_sucesso(self):
        self._enviar_arquivo()

        response = self.client.post(reverse("confirmar_nota_fiscal"))

        self.assertRedirects(response, reverse("upload_nota_fiscal"))
        self.assertEqual(NotaFiscal.objects.count(), 1)
        self.assertEqual(Parcela.objects.count(), 1)
        textos = [str(m) for m in get_messages(response.wsgi_request)]
        self.assertTrue(any("Registro lançado com sucesso" in t for t in textos))

    def test_confirmar_sem_dados_pendentes_nao_grava(self):
        response = self.client.post(reverse("confirmar_nota_fiscal"))

        self.assertRedirects(response, reverse("upload_nota_fiscal"))
        self.assertEqual(NotaFiscal.objects.count(), 0)

    def test_confirmar_exige_login(self):
        self.client.post(reverse("logout"))

        response = self.client.post(reverse("confirmar_nota_fiscal"))

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response.url)
        self.assertEqual(NotaFiscal.objects.count(), 0)

    def test_confirmar_nao_aceita_get(self):
        response = self.client.get(reverse("confirmar_nota_fiscal"))

        self.assertEqual(response.status_code, 405)


# ---------------------------------------------------------------------------
# Telas "Manter ..." (layout: tabela vazia, Busca/Todos, ordenação, exclusão lógica)
# ---------------------------------------------------------------------------
from .models import STATUS_ATIVO, STATUS_INATIVO


class CadastrosTestBase(TestCase):
    def setUp(self):
        self.client.post(reverse("login"), {"username": "admin", "password": "admin"})
        self.ativo = Fornecedor.objects.create(
            razao_social="IGUAÇU MAQUINAS LTDA", nome_fantasia="Iguaçu", cnpj="11.111.111/0001-00"
        )
        self.inativo = Fornecedor.objects.create(
            razao_social="ZETA PECAS LTDA",
            cnpj="22.222.222/0001-00",
            status=STATUS_INATIVO,
        )

    def lista(self, **params):
        return self.client.get(reverse("cadastro_lista", args=["fornecedores"]), params)


class ListaCadastroTests(CadastrosTestBase):
    def test_tabela_comeca_vazia(self):
        response = self.lista()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["linhas"], [])
        self.assertNotContains(response, "IGUAÇU MAQUINAS LTDA")

    def test_todos_carrega_somente_ativos(self):
        response = self.lista(todos="1")

        self.assertContains(response, "IGUAÇU MAQUINAS LTDA")
        self.assertNotContains(response, "ZETA PECAS LTDA")

    def test_busca_encontra_ativos_e_inativos(self):
        response = self.lista(q="LTDA")

        self.assertContains(response, "IGUAÇU MAQUINAS LTDA")
        self.assertContains(response, "ZETA PECAS LTDA")

    def test_busca_por_mais_de_um_elemento(self):
        # "iguaçu" está na razão social e "11.111" no CNPJ do mesmo registro
        response = self.lista(q="iguaçu 11.111")
        self.assertContains(response, "IGUAÇU MAQUINAS LTDA")

        # termos que não pertencem ao mesmo registro não retornam nada
        response = self.lista(q="iguaçu 22.222")
        self.assertEqual(response.context["linhas"], [])
        self.assertContains(response, "Nenhum registro encontrado.")

    def test_ordenacao_por_coluna(self):
        crescente = [l["obj"].pk for l in self.lista(q="LTDA", ordem="razao_social", dir="asc").context["linhas"]]
        decrescente = [l["obj"].pk for l in self.lista(q="LTDA", ordem="razao_social", dir="desc").context["linhas"]]

        self.assertEqual(crescente, [self.ativo.pk, self.inativo.pk])
        self.assertEqual(decrescente, [self.inativo.pk, self.ativo.pk])

    def test_ordenacao_ignora_campo_invalido(self):
        response = self.lista(todos="1", ordem="campo_que_nao_existe")

        self.assertEqual(response.status_code, 200)

    def test_cadastro_inexistente_retorna_404(self):
        response = self.client.get(reverse("cadastro_lista", args=["inexistente"]))

        self.assertEqual(response.status_code, 404)

    def test_exige_login(self):
        self.client.post(reverse("logout"))

        response = self.lista(todos="1")

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response.url)


class FormularioCadastroTests(CadastrosTestBase):
    def test_create_define_status_ativo_mesmo_se_enviado_outro(self):
        response = self.client.post(
            reverse("cadastro_novo", args=["fornecedores"]),
            {
                "razao_social": "NOVA EMPRESA LTDA",
                "nome_fantasia": "",
                "cnpj": "33333333000100",
                "status": STATUS_INATIVO,
            },
        )

        self.assertEqual(response.status_code, 302)
        novo = Fornecedor.objects.get(razao_social="NOVA EMPRESA LTDA")
        self.assertEqual(novo.status, STATUS_ATIVO)
        self.assertEqual(novo.cnpj, "33.333.333/0001-00")

    def test_update_mantem_status_do_registro(self):
        response = self.client.post(
            reverse("cadastro_editar", args=["fornecedores", self.inativo.pk]),
            {
                "razao_social": "ZETA PECAS NOVA LTDA",
                "nome_fantasia": "",
                "cnpj": "22.222.222/0001-00",
                "status": STATUS_ATIVO,  # tentativa de alterar pelo campo oculto
            },
        )

        self.assertEqual(response.status_code, 302)
        self.inativo.refresh_from_db()
        self.assertEqual(self.inativo.razao_social, "ZETA PECAS NOVA LTDA")
        self.assertEqual(self.inativo.status, STATUS_INATIVO)

    def test_cnpj_invalido_e_recusado(self):
        response = self.client.post(
            reverse("cadastro_novo", args=["fornecedores"]),
            {"razao_social": "X LTDA", "cnpj": "123", "status": STATUS_ATIVO},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "CNPJ com 14 dígitos")
        self.assertFalse(Fornecedor.objects.filter(razao_social="X LTDA").exists())

    def test_cnpj_duplicado_e_recusado(self):
        response = self.client.post(
            reverse("cadastro_novo", args=["fornecedores"]),
            {"razao_social": "OUTRA LTDA", "cnpj": "11111111000100", "status": STATUS_ATIVO},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(Fornecedor.objects.count(), 2)

    def test_tipo_despesa_e_salvo_em_maiusculas(self):
        self.client.post(
            reverse("cadastro_novo", args=["tipos-despesa"]),
            {"nome": "  manutenção   e operação ", "status": STATUS_ATIVO},
        )

        self.assertTrue(TipoDespesa.objects.filter(nome="MANUTENÇÃO E OPERAÇÃO").exists())

    def test_faturado_valida_cpf(self):
        self.client.post(
            reverse("cadastro_novo", args=["faturados"]),
            {"nome_completo": "BELTRANO DA SILVA", "cpf": "99999999999", "status": STATUS_ATIVO},
        )

        self.assertEqual(Faturado.objects.get().cpf, "999.999.999-99")


class ExclusaoLogicaTests(CadastrosTestBase):
    def test_excluir_apenas_inativa_o_registro(self):
        response = self.client.post(
            reverse("cadastro_inativar", args=["fornecedores", self.ativo.pk]),
            {"voltar": "todos=1"},
        )

        self.assertRedirects(
            response,
            reverse("cadastro_lista", args=["fornecedores"]) + "?todos=1",
            fetch_redirect_response=False,
        )
        self.ativo.refresh_from_db()
        self.assertEqual(self.ativo.status, STATUS_INATIVO)
        self.assertEqual(Fornecedor.objects.count(), 2)  # nada foi apagado

    def test_reativar_registro_inativo(self):
        self.client.post(reverse("cadastro_reativar", args=["fornecedores", self.inativo.pk]))

        self.inativo.refresh_from_db()
        self.assertEqual(self.inativo.status, STATUS_ATIVO)

    def test_inativar_nao_aceita_get(self):
        response = self.client.get(reverse("cadastro_inativar", args=["fornecedores", self.ativo.pk]))

        self.assertEqual(response.status_code, 405)

    def test_lista_mostra_reativar_para_inativos_e_excluir_para_ativos(self):
        response = self.lista(q="LTDA")

        self.assertContains(response, "Reativar")
        self.assertContains(response, "Excluir")


class LancamentoComCadastroInativoTests(TestCase):
    def test_consulta_sinaliza_inativo_e_lancamento_reativa(self):
        fornecedor = Fornecedor.objects.create(
            razao_social="IGUAÇU MAQUINAS LTDA",
            cnpj="11.111.111/0001-00",
            status=STATUS_INATIVO,
        )

        itens = _por_chave(consultar_existencia(_dados()))
        self.assertTrue(itens["fornecedor"]["existe"])
        self.assertTrue(itens["fornecedor"]["inativo"])

        resultado = registrar_nota_fiscal(_dados())

        fornecedor.refresh_from_db()
        self.assertEqual(fornecedor.status, STATUS_ATIVO)
        self.assertEqual(resultado.reativados, ["Fornecedor"])
