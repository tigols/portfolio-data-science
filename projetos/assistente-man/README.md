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
- **Limiar atual:** se a distância do 1º hit for `> 20`, trata como busca fraca e oferece indexar. Esse número vale para o modelo multilíngue atual; não reaproveite limiares do `all-MiniLM-L6-v2` (~1,2–1,5).
- **Como calibrar o limiar (treino × teste):** use um conjunto **pequeno e separado** (~5 perguntas) mais 2–3 perguntas **fora da base**, anote a distância do 1º hit nos dois grupos e escolha o corte. **Não** ajuste o limiar olhando as mesmas ~20 perguntas da avaliação — isso vicia a régua (otimismo), como calibrar hiperparâmetro no conjunto de teste no R.
- **`n_results` vs limiar vs chunk:** acerto com distância “alta” → ajuste o limiar. Texto incompleto → chunk. Mais contexto para o LLM → `n_results`. Subir `n_results` não aproxima o 1º hit.
- **Persistência:** `dados_chroma/` no disco e no `.gitignore`.
- **Segredos:** `.env` no `.gitignore`; nunca commitar a chave da OpenAI.
- **Comando sem man page / já indexado:** o fluxo avisa e não grava de novo. Padronizar o nome (`strip` + minúsculas) evita `"grep "` e `"grep"` como entradas diferentes.

### Métricas de recuperação (hit@k e MRR)

Unidade do ranking: **trecho (chunk)**, não man page distinta. Com `n_results=5`, o k é **5 trechos**.

| Métrica | Definição neste projeto |
|---------|---------------------------|
| **hit@5** | 1 se **algum** dos 5 trechos recuperados veio de uma man page aceita para a pergunta; 0 caso contrário. Vários trechos da mesma página contam como **um** acerto, não três. |
| **MRR** | Inverso da posição (1-based) do **primeiro** trecho cuja man page é aceita. Se o primeiro trecho certo está na posição 3 → \(1/3\). Se nenhum dos 5 for da página certa → 0. |

Quem ler “hit@5” neste README deve assumir **5 trechos**, não “5 comandos únicos”.

**Com muitos documentos na base:** cada man page vira dezenas/centenas de pedaços. Com ~4 mil chunks indexados, a busca global compete com páginas parecidas (`ps`×`top`×`kill`, `find`×`du`×`df`, `man`×`sudo`). Por isso:

- acertar o **1º** trecho é mais difícil do que acertar **algum** dos 5 (hit@5);
- hit@5 pode ser 1 mesmo com 1º hit “errado” (ex.: `grep` com 1º=`man` e `grep` na posição 3);
- o LLM às vezes responde bem mesmo com hit@5 = 0 (usou trechos vizinhos ou o prompt ainda deixou passar conhecimento próprio — isso **não** conta como hit);
- perguntas fora da base podem ter distância parecida com as de dentro (~13–15); o limiar 20 sozinho quase não as separa — o “não sei” do LLM ajuda.

### Relatório de avaliação

Script: `avaliar_perguntas.py` (mesma coleção e modelo do `main`).

```bash
source .venv/bin/activate
python projetos/assistente-man/avaliar_perguntas.py          # com LLM
python projetos/assistente-man/avaliar_perguntas.py --sem-llm  # só busca + hit@5
```

Gera `relatorio_avaliacao_YYYYMMDD_HHMMSS.txt` na pasta do projeto.

**Rodada de exemplo** (2026-12-16, ~4287 documentos, multilíngue, `n_results=5`, limiar 20):

| | Resultado |
|---|-----------|
| hit@5 nas 20 perguntas “dentro da base” | **14/20 (70%)** |
| Distância do 1º hit (dentro) | ~7,6 a ~14,7 (nenhuma > 20 → limiar não bloqueou) |
| 2 perguntas fora (K8s / Dockerfile) | dist ~13–15; LLM recusou (ok); limiar também não bloqueou |

Exemplos do relatório:

| # | Esperado | dist 1º | 1º hit | hit@5 | pos | Leitura |
|---|----------|---------|--------|-------|-----|---------|
| 1 | `ls` | 10,61 | `ls` | sim | 1 | Caso limpo: ranking e LLM alinhados (`ls -a`). |
| 3 | `grep` | 9,87 | `man` | sim | 3 | 1º trecho errado, mas `grep` entrou no top-5 → hit@5 = 1; LLM ainda falou de `grep -r`. |
| 4 | `man` | 14,66 | `sudo` | **não** | — | Nenhum dos 5 veio de `man`; mesmo assim o LLM citou `man ls` (não use isso como hit). |
| 7 | `mv` | 9,63 | `curl` | **não** | — | Recuperação falhou; LLM recusou por falta de contexto (comportamento desejável). |
| 17 | `ps` | 7,59 | `top` | sim | 2 | Páginas “de processo” competem; `ps` veio em 2º → hit@5 = 1, MRR = 1/2. |
| 21 | fora | 14,56 | `systemctl` | — | — | Distância no mesmo patamar das boas; quem segura é o LLM (“não tenho informações”). |

Conclusão prática: com base grande, olhe **hit@5 e posição**, não só a distância absoluta. Calibre o limiar também com perguntas fora da base; se as distâncias se sobrepõem, o corte por distância precisa de outro critério (ou confiar mais no “não sei” do modelo).

### Próximo passo

Orquestrar o fluxo com **LangGraph** (passo 6): nós para indexar, buscar e responder, em vez do `while` com menu no `main`.
