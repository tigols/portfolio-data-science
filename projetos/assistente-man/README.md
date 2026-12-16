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

Branch / PR: `feat/rag-man-pages` (PR #15)  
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
- **`n_results` vs limiar vs chunk:** acerto com distância “alta” → ajuste o limiar. Texto incompleto → chunk. Mais contexto para o LLM → `n_results`. Subir `n_results` não aproxima o 1º hit.
- **Persistência:** `dados_chroma/` no disco e no `.gitignore`.
- **Segredos:** `.env` no `.gitignore`; nunca commitar a chave da OpenAI.
- **Comando sem man page / já indexado:** o fluxo avisa e não grava de novo.

### Próximo passo

Orquestrar o fluxo com **LangGraph** (passo 6): nós para indexar, buscar e responder, em vez do `while` com menu no `main`.
