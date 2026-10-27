## Acesso à aplicação

O acesso de demonstração usa o usuário `admin` e a senha `admin`.

link para acessar a aplicação: https://app-leitor-nf.onrender.com/login/
link para acessar o vídeo: https://youtu.be/eTjhk2gayO0
link para acessar o repositório: https://github.com/AleeNogueira/App-Leitor-NF
## Setup inicial

1. Clone o repositório.
2. Crie um ambiente virtual:

```powershell
python -m venv .venv
```

3. Ative o ambiente virtual:

```powershell
.\.venv\Scripts\Activate.ps1
```
Se erro execute 
```powershell
Set-ExecutionPolicy RemoteSigned -Scope CurrentUser
``` 
e depois o comando 
```powershell
.\.venv\Scripts\Activate.ps1
```

4. Instale as dependências:

```powershell
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

5. Crie um arquivo `.env` com base no exemplo:

```powershell
Copy-Item .env.example .env
```

6. Preencha as variáveis no `.env`:

```env
SECRET_KEY=sua-chave-secreta
DEBUG=True
ALLOWED_HOSTS=localhost,127.0.0.1,0.0.0.0
GEMINI_API_KEY=sua_chave_do_gemini
DATABASE_URL=sqlite:///db.sqlite3
```

7. Execute as migrações:

```powershell
python manage.py migrate
```
8. Para criar uma nova chave no SECRET_KEY:
```porwershell
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

```powershell
python manage.py migrate
```

9. Inicie o servidor:

```powershell
python manage.py runserver
```

10. Acesse:

```text
http://127.0.0.1:8000/
```

## Fluxo da aplicação (2ª etapa)

1. Faça login e envie o PDF da nota fiscal.
2. O Gemini extrai os dados (1ª etapa).
3. O sistema **consulta o banco de dados** e mostra o resultado na tela:
   - `FORNECEDOR` (por CNPJ), `FATURADO` (por CPF) e `DESPESA` (por classificação)
   - `EXISTE – ID: n` (azul) ou `NÃO EXISTE` (vermelho)
4. Ao clicar em **Confirmar e lançar registro**, o sistema, em uma única transação:
   - cria o fornecedor, o faturado e a classificação de despesa que não existirem;
   - cria o registro do movimento (nota fiscal / conta a pagar) e sua(s) parcela(s);
   - informa que o registro foi lançado com sucesso.

Regras: uma nota (mesmo fornecedor + número) não pode ser lançada duas vezes; se a nota
não trouxer parcelas, é criada uma parcela única com o valor total.

Para rodar os testes: `python manage.py test`

## Cadastros (Manter Fornecedor / Faturado / Tipo de Despesa)

Menu lateral **Cadastros**, com o layout recomendado no projeto:

- a tabela começa vazia e é carregada pela **Busca** ou pelo botão **Todos**;
- **Todos** traz somente registros `ATIVO`; a **Busca** encontra ativos e inativos;
- a busca aceita mais de um termo (ex.: `iguaçu 11.111`) em vários campos;
- clique no cabeçalho da coluna para ordenar (crescente/decrescente);
- ações na tabela: **Editar** e **Excluir** (lógico). Para registros `INATIVO` aparece **Reativar**;
- o campo `status` é oculto: `ATIVO` no cadastro, mantido na edição, `INATIVO` ao excluir.

Cadastros nunca são apagados do banco. Ao lançar uma nota fiscal que use um cadastro
`INATIVO`, ele é reativado automaticamente e o usuário é avisado.

Após atualizar o código, rode `python manage.py migrate` (migration `0002_status_cadastros`).
