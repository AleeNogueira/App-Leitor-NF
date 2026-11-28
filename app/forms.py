import re

from django import forms

from .models import (
    STATUS_ATIVO,
    Faturado,
    Fornecedor,
    TipoDespesa,
)
from .services import formatar_cnpj, formatar_cpf, normalizar_despesa


class UploadNotaFiscalForm(forms.Form):
    arquivo = forms.FileField(
        label="Arquivo da Nota Fiscal",
        widget=forms.ClearableFileInput(attrs={"class": "form-control"}),
    )


class LoginForm(forms.Form):
    username = forms.CharField(
        label="Usuário",
        max_length=150,
        widget=forms.TextInput(attrs={"autocomplete": "username", "autofocus": True}),
    )
    password = forms.CharField(
        label="Senha",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )


# ---------------------------------------------------------------------------
# Formulários dos cadastros (Manter Fornecedor / Faturado / Tipo de Despesa)
# ---------------------------------------------------------------------------

def _digitos(valor):
    return re.sub(r"\D", "", valor or "")


class CadastroForm(forms.ModelForm):
    """
    Base dos formulários de cadastro.

    O campo STATUS é oculto: no CREATE vale sempre ATIVO e no UPDATE mantém o
    valor atual do registro (mesmo que o navegador envie outro valor).
    A mudança de status só acontece pelas ações Excluir (inativar) e Reativar.
    """

    status = forms.CharField(
        required=False, initial=STATUS_ATIVO, widget=forms.HiddenInput()
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for campo in self.fields.values():
            if not isinstance(campo.widget, forms.HiddenInput):
                campo.widget.attrs.setdefault("class", "form-control")

    def clean_status(self):
        if self.instance is not None and self.instance.pk:
            return self.instance.status
        return STATUS_ATIVO


class FornecedorForm(CadastroForm):
    class Meta:
        model = Fornecedor
        fields = ["razao_social", "nome_fantasia", "cnpj", "status"]

    def clean_cnpj(self):
        valor = self.cleaned_data["cnpj"]
        if len(_digitos(valor)) != 14:
            raise forms.ValidationError("Informe um CNPJ com 14 dígitos.")
        return formatar_cnpj(valor)


class FaturadoForm(CadastroForm):
    class Meta:
        model = Faturado
        fields = ["nome_completo", "cpf", "status"]

    def clean_cpf(self):
        valor = self.cleaned_data["cpf"]
        if len(_digitos(valor)) != 11:
            raise forms.ValidationError("Informe um CPF com 11 dígitos.")
        return formatar_cpf(valor)


class TipoDespesaForm(CadastroForm):
    class Meta:
        model = TipoDespesa
        fields = ["nome", "status"]

    def clean_nome(self):
        return normalizar_despesa(self.cleaned_data["nome"])


# ---------------------------------------------------------------------------
# 3ª etapa - Consulta com RAG
# ---------------------------------------------------------------------------

class ConsultaRAGForm(forms.Form):
    MODOS = [
        ("simples", "RAG Simples (palavras-chave)"),
        ("semantico", "RAG Semântico (embeddings)"),
        ("ambos", "Comparar os dois"),
    ]

    pergunta = forms.CharField(
        label="Pergunta",
        max_length=500,
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "rows": 3,
                "placeholder": "Ex.: Quanto foi gasto com manutenção e quais notas estão em aberto?",
            }
        ),
    )
    modo = forms.ChoiceField(label="Tipo de busca", choices=MODOS, initial="simples")
