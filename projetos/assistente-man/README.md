## Projeto: Assistente de terminal com RAG nas man pages

Um assistente que responde dúvidas sobre comandos do Linux sem sair do terminal, usando as `man` pages como base de conhecimento (RAG). Depois, o fluxo será orquestrado com LangGraph.

### Roteiro

1. Extrair o texto das man pages para o Python — **feito**
2. Quebrar o texto em pedaços (chunks) — **feito**
3. Gerar embeddings — próximo
4. Guardar num banco vetorial e buscar os trechos mais parecidos
5. Gerar a resposta com um LLM usando os trechos como contexto
6. Orquestrar o fluxo com LangGraph

### Ideia do RAG (em uma frase)

A pergunta vira um vetor; o banco devolve os pedaços de man page mais próximos em significado; o LLM responde só com esse contexto, em vez de “inventar” o comando.

Não é scraping da internet: o `man` roda na máquina e o Python captura a saída (`subprocess`, equivalente ao `system2()` do R).

### O que já existe

Branch: `feat/rag-man-pages`  
Código: `projetos/assistente-man/main.py`

| Função | Papel |
|--------|--------|
| `ler_comando(comando)` | Roda `man <comando>`, devolve o texto como `str` |
| `gerar_chunk(texto, tamanho)` | Parte em parágrafos (`\n\n`), junta até perto do `tamanho`; se um bloco sozinho for maior, fatia em pedaços fixos |
| `main()` | Loop no terminal: lê um comando, mostra a man page e inspeciona os pedaços |

Como testar (com o `.venv` ativo, na raiz do repo):

```bash
source .venv/bin/activate
python projetos/assistente-man/main.py
```

Digite um comando existente no Ubuntu/WSL (ex.: `ls`, `grep`). Confira `len(pedacos)` e o conteúdo de `pedacos[0]`.

### Pontos de atenção

- **Onde roda:** as man pages existem no Ubuntu e no WSL. No Windows nativo, `man` em geral não está disponível.
- **Formatação do `man`:** a saída pode trazer negrito com backspaces (`\b`) e tabs (`\t`). Para texto mais limpo, o caminho é `man <comando> | col -bx` (ainda dá para melhorar o `ler_comando`).
- **Não passar o nome do comando no lugar do texto:** `gerar_chunk("ls", 500)` vira um pedaço só. O certo é `texto = ler_comando(comando)` e depois `gerar_chunk(texto, tamanho)`.
- **Tamanho do chunk:** valores na casa de 300–500 caracteres são um começo razoável. Muito pequeno perde contexto; muito grande mistura assuntos e a busca piora.
- **Corte no meio do tópico:** juntar por parágrafo reduz o problema, mas não elimina. Melhorias futuras: overlap entre pedaços ou corte pelas seções (`NAME`, `SYNOPSIS`, `DESCRIPTION`).
- **Ainda não há banco nem LLM:** os pedaços existem só na memória enquanto o programa roda. Persistência (Chroma ou similar) entra no passo 4.
- **Comando inexistente:** se não houver man page, trate o `returncode` / stderr do `subprocess` — hoje o fluxo assume que o comando existe.

### Próximo passo

Escrever `gerar_embedding(texto)` (e depois uma versão para a lista de pedaços): cada string vira um vetor numérico. Começar com um modelo local pequeno (`sentence-transformers`), sem API paga. Só depois indexar no banco vetorial.
