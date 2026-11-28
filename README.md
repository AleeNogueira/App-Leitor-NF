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

## Consulta Inteligente com RAG (3ª etapa)

Menu lateral **Consultas → Consulta Inteligente (RAG)** (`/consulta/`): o usuário digita uma
pergunta em linguagem natural sobre o banco de dados e recebe uma resposta elaborada pelo
LLM (Gemini), junto com os trechos do banco que foram usados como contexto.

### Como funciona

1. **Base de conhecimento** (`app/agents/agent2/documentos.py`): os registros do banco viram
   documentos de texto: um por **nota fiscal** (fornecedor, faturado, despesa, produtos, valor e
   parcelas), um por **fornecedor**, **faturado** e **tipo de despesa** (com totais) e um
   **resumo geral** (total lançado, parcelas em aberto, vencidas e próximos vencimentos).
2. **Recuperação**, com dois métodos selecionáveis na tela:
   - **RAG Simples** (`rag_simples.py`): busca por palavras-chave. Normaliza o texto (minúsculas,
     sem acento, sem stopwords, singular/plural) e ranqueia os documentos com **BM25**.
     Só encontra termos que aparecem literalmente.
   - **RAG Semântico / Embeddings** (`rag_embeddings.py`): cada documento é convertido em vetor
     pelo modelo `gemini-embedding-001`. A pergunta também vira vetor e os documentos mais
     próximos (similaridade do cosseno) são escolhidos. Entende sinônimos e significado
     (ex.: "conserto do trator" encontra notas de MANUTENÇÃO). Os vetores ficam salvos na tabela
     `EmbeddingDocumento` e só são recalculados quando o registro muda.
3. **Geração** (`llm.py`): os documentos recuperados (top 5) são enviados ao Gemini com
   instruções para responder **somente** com base no contexto, citando notas, valores e datas.

A opção **Comparar os dois** executa as duas buscas para a mesma pergunta, lado a lado.

### Executando

```powershell
python manage.py migrate                 # cria a tabela de embeddings (0003)
python manage.py popular_dados_exemplo   # opcional: cria 5 notas fictícias para teste
python manage.py runserver
```

A chave `GEMINI_API_KEY` do `.env` precisa ser válida. Variáveis opcionais: `GEMINI_MODEL`,
`GEMINI_EMBEDDING_MODEL`, `GEMINI_EMBEDDING_DIM` (768), `RAG_TOP_K` (5) e
`RAG_SIMILARIDADE_MINIMA` (0.0).

Sugestões de perguntas para os prints:

- Simples: "Liste os fornecedores e o total de cada um." / "Quais parcelas estão em aberto?"
- Semântica: "Comprei algum item para conserto do trator?" / "Quanto gastei com adubo e sementes?"

Testes da etapa: `python manage.py test app.tests_rag`. Antes de rodar todos os testes,
execute `python manage.py collectstatic --noinput`, porque o WhiteNoise exige o manifest dos estáticos.
