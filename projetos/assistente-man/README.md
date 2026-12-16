## Projeto: Assistente de terminal com RAG nas man pages

Um assistente que responde dúvidas sobre comandos do Linux sem sair do terminal, usando as `man` pages como base de conhecimento (RAG). A orquestração com LangGraph fica para a próxima etapa.

### Roteiro

1. Extrair o texto das man pages para o Python — **feito**
2. Quebrar o texto em pedaços (chunks) — **feito**
3. Gerar embeddings — **feito**
4. Guardar num banco vetorial e buscar os trechos mais parecidos — **feito**
5. Gerar a resposta com um LLM usando os trechos como contexto — **feito**
6. Orquestrar o fluxo com LangGraph — próximo

### Ideia do RAG (em uma frase)

A pergunta vira um vetor; o Chroma devolve os pedaços de man page mais próximos em significado (busca na base **inteira**); a OpenAI responde só com esse contexto. Se a busca for fraca, o programa oferece indexar um comando novo.

Não é scraping da internet: o `man` roda na máquina e o Python captura a saída (`subprocess`, equivalente ao `system2()` do R).

### O que já existe

Na `main`.  
Código: `projetos/assistente-man/main.py`

| Função / peça | Papel |
|---------------|--------|
| `ler_comando(comando)` | Roda `man <comando>`, devolve o texto como `str` |
| `gerar_chunk(texto, tamanho)` | Parte em parágrafos (`\n\n`), junta até perto do `tamanho`; bloco grande demais é fatiado |
| `gerar_embedding(modelo, texto)` | Vetor com `paraphrase-multilingual-MiniLM-L12-v2` (melhor para pergunta em PT × man em EN) |
| Chroma (`dados_chroma/`) | Coleção `man_pages`: documentos + embeddings + metadado `comando` |
| `montar_contexto(resultado)` | Junta os trechos do `query` numa string |
| `perguntar_llm(pergunta, contexto)` | Chama a OpenAI (`OPENAI_MODEL`) só com o contexto |
| `comandos_lidos` | `set` carregado dos metadados do Chroma; evita reindexar o mesmo comando |

**Menu no terminal (`P` / `I` / `L` / `S`):**

- **P** — perguntar (busca global no Chroma → limiar no **melhor** hit → LLM)
- **I** — indexar um comando novo (`man` → chunks → embeddings → `add`)
- **L** — listar comandos já indexados
- **S** — sair

A cada volta do loop a tela é limpa (`clear`). Depois de indexar ou responder, o programa espera Enter antes de voltar ao menu.

### Como rodar

Na raiz do repo, com o `.venv` ativo:

```bash
source .venv/bin/activate
python projetos/assistente-man/main.py
```

Variáveis no `.env` (raiz do repo, **não** versionado):

```text
OPENAI_API_KEY=...
OPENAI_MODEL=gpt-4o-mini
```

Dependências principais: `sentence-transformers`, `chromadb`, `openai`, `python-dotenv` (ver `requirements.txt` na raiz). O PyTorch deste ambiente é a build **CPU** (`torch==...+cpu`).

### Pontos de atenção

- **Onde roda:** as man pages existem no Ubuntu e no WSL. No Windows nativo, `man` em geral não está disponível.
- **Formatação do `man`:** a saída pode trazer negrito com backspaces (`\b`) e tabs (`\t`). Para texto mais limpo: `man <comando> | col -bx` (ainda dá para melhorar o `ler_comando`).
- **Tamanho do chunk:** ~500 caracteres.
- **Troca de modelo de embedding:** apague o índice antigo (`rm -rf projetos/assistente-man/dados_chroma`) e reindexe. Vetores de modelos diferentes não misturam; a **escala das distâncias** também muda — o limiar precisa ser recalibrado.
- **Limiar (`> 20` no 1º hit):** fica como está. Na prática a **distância sozinha não separa** bem perguntas fora da base (elas caem ~13–15, no mesmo patamar das boas). O “não sei” do LLM ajuda hoje; a ideia é o **LangGraph** tratar isso na próxima etapa (roteamento / fallback), não polir o número do limiar agora.
- **`n_results` vs chunk:** texto incompleto → chunk. Mais contexto para o LLM → `n_results`. Subir `n_results` não aproxima o 1º hit.
- **Persistência:** `dados_chroma/` no disco e no `.gitignore`.
- **Segredos:** `.env` no `.gitignore`; nunca commitar a chave da OpenAI.
- **Comando sem man page / já indexado:** o fluxo avisa e não grava de novo. Padronizar o nome (`strip` + minúsculas) evita `"grep "` e `"grep"` como entradas diferentes.

### Métricas de recuperação (hit@k e MRR)

Unidade do ranking: **trecho (chunk)**, não man page distinta. Com `n_results=5`, o k é **5 trechos**.

| Métrica | Definição neste projeto |
|---------|---------------------------|
| **hit@5** | 1 se **algum** dos 5 trechos recuperados veio de uma man page **aceita** para a pergunta; 0 caso contrário. Vários trechos da mesma página contam como **um** acerto, não três. |
| **MRR** | Média, nas perguntas dentro da base, de \(1/\text{posição}\) do **primeiro** trecho cuja página é aceita (0 se nenhum dos 5 servir). |

Quem ler “hit@5” neste README deve assumir **5 trechos**, não “5 comandos únicos”.

**Perguntas ambíguas (mais de uma página aceita):** um trecho conta como hit quando o conteúdo responde à pergunta, mesmo vindo da man page de outro comando. O autor faz esse juízo em cada pergunta; a lista `PAGINAS_ACEITAS` guarda a decisão, e qualquer trecho dessas páginas conta. No domínio de processos, `kill` aceita `kill`, `ps` e `top`: a página do `top` documenta o comando interativo `k` para encerrar um processo, e a do `ps` também ajuda a responder à pergunta do `kill`. `ps` aceita `ps` e `top`; `top` aceita `top` e `ps`. As demais aceitam só o comando esperado. Esse critério pode deixar hit@5 e o MRR mais altos do que um match estrito pelo nome da página.

**Com muitos documentos na base:** cada man page vira dezenas/centenas de pedaços. Com ~4 mil chunks indexados, a busca global compete com páginas parecidas (`ps`×`top`×`kill`, `find`×`du`×`df`, `man`×`sudo`). Por isso:

- acertar o **1º** trecho é mais difícil do que acertar **algum** dos 5 (hit@5);
- hit@5 pode ser 1 mesmo com 1º hit “errado” (ex.: `grep` com 1º=`man` e `grep` na posição 3);
- o LLM às vezes responde bem mesmo com hit@5 = 0 (isso **não** conta como hit);
- perguntas fora da base podem ter distância parecida com as de dentro — o limiar por distância não resolve; LangGraph entra na próxima etapa.

### Relatório de avaliação

Script: `avaliar_perguntas.py` (mesma coleção e modelo do `main`).

```bash
source .venv/bin/activate
python projetos/assistente-man/avaliar_perguntas.py          # com LLM
python projetos/assistente-man/avaliar_perguntas.py --sem-llm  # só busca + hit@5 + MRR
```

Gera na pasta do projeto:

- `relatorio_avaliacao_YYYYMMDD_HHMMSS.txt` — leitura humana  
- `metricas_avaliacao_YYYYMMDD_HHMMSS.csv` e `metricas_avaliacao.csv` — uma linha por pergunta + linha `RESUMO` com **hit@5** e **MRR** médios (coluna `nota_0a2` vazia para nota manual, se quiser)

Guarde o CSV como baseline antes do LangGraph: a comparação “antes/depois” é a história do portfólio.

**Rodada de exemplo** (2026-12-16, ~4287 documentos; `metricas_avaliacao.csv` já usa as páginas aceitas):

| | Resultado |
|---|-----------|
| hit@5 nas 20 | **15/20 = 0,75** |
| MRR | **≈ 0,50** (0,5033 no CSV) |
| Distância do 1º hit (dentro) | ~7,6 a ~14,7 (nenhuma > 20) |
| 2 perguntas fora | dist ~13–15; limiar não bloqueou |

A rodada anterior, com uma página por pergunta, teve hit@5 **14/20**.

Exemplos:

| # | Esperado | dist 1º | 1º hit | hit@5 | pos | Leitura |
|---|----------|---------|--------|-------|-----|---------|
| 1 | `ls` | 10,61 | `ls` | sim | 1 | Caso limpo. |
| 3 | `grep` | 9,87 | `man` | sim | 3 | 1º errado, `grep` no top-5. |
| 14 | `kill` | 8,13 | `ps` | sim | 1 | `ps` responde à pergunta; MRR = 1. |
| 15 | `top` | 10,51 | `ps` | sim | 1 | `ps` é página aceita para `top`. |
| 17 | `ps` | 7,59 | `top` | sim | 1 | `top` responde à pergunta; MRR = 1. |
| 21 | fora | 14,56 | `systemctl` | — | — | Distância no patamar das boas. |

### Próximo passo

**LangGraph** (passo 6): orquestrar indexar / buscar / responder — inclusive o caso “fora da base”, em vez de depender do limiar de distância.