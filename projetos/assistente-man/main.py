import subprocess
from sentence_transformers import SentenceTransformer
import chromadb
from pathlib import Path
from dotenv import load_dotenv
from openai import OpenAI
import os

load_dotenv()  # lê o .env e coloca no ambiente
cliente_openai = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))


# Comandos do Linux
def ler_comando(comando: str) -> str:
    try:
        texto = subprocess.run(["man", comando],
                                capture_output=True,
                                text=True,
                                encoding="utf-8",
                                )
        return texto.stdout
    except subprocess.CalledProcessError as e:
        return f"Erro ao executar o comando: {e}"


def gerar_chunk(texto: str, tamanho: int) -> list[str]:
    """Junta os paragrafos ate perto do tamanho maximo"""
    if not isinstance(texto, str):
        raise ValueError("texto deve ser uma string")
    if not isinstance(tamanho, int):
        raise ValueError("tamanho deve ser um inteiro")
    if tamanho <= 0:
        raise ValueError("tamanho deve ser maior que 0")
    if not texto:
        return []

    blocos = texto.split("\n\n")
    pedacos = []
    acumulado = ""

    for bloco in blocos:
        # Bloco sozinho já maior que o limite: fatia em pedaços fixos.
        if len(bloco) > tamanho:
            if acumulado: # se ja tiver algo acumulado, adiciona ao pedaco e reinicia o acumulado
                pedacos.append(acumulado)
                acumulado = ""
            for i in range(0, len(bloco), tamanho): # fatia o bloco em pedacos fixos
                pedacos.append(bloco[i : i + tamanho])
            continue # continua para o proximo bloco

        # Cabe no acumulado? Cola. Senão, guarda o acumulado e recomeça.
        if not acumulado:
            acumulado = bloco
        elif len(acumulado) + 2 + len(bloco) <= tamanho: # se o acumulado cabe no limite, adiciona o bloco ao acumulado
            acumulado = acumulado + "\n\n" + bloco
        else: # se o acumulado nao cabe no limite, adiciona o acumulado ao pedaco e reinicia o acumulado
            pedacos.append(acumulado)
            acumulado = bloco

    if acumulado: # se ainda houver algo acumulado, adiciona ao pedaco
        pedacos.append(acumulado)

    return pedacos


# Gerando o embedding do texto
def gerar_embedding(modelo: SentenceTransformer, texto: str) -> list[float]:
    return modelo.encode(texto).tolist()

# Montando o contexto para a pergunta
def montar_contexto(resultado) -> str:
    # 'resultado' é um objeto do chromadb que contém a chave 'documents' que é uma lista de strings com os trechos mais relevantes.
    trechos = resultado["documents"][0]
    return "\n\n---\n\n".join(trechos)

def perguntar_llm(pergunta: str, contexto: str) -> str:
    # Aqui é importante definir bem o System Prompt, para que o LLM entenda o que ele deve fazer e o que não deve fazer.
    resposta = cliente_openai.chat.completions.create(
        model=os.getenv("OPENAI_MODEL"),
        messages=[
            {"role": "system", "content": "Você é um assistente de manuais de Linux. Responda em português brasileiro. Pergunte se o usuário deseja algo mais. Seja educado e amigável. Use apenas o contexto fornecido para responder a pergunta. Se não houver contexto suficiente, diga que não tem informações sobre o comando."},
            {"role": "user", "content": f"Pergunta: {pergunta}\n\nContexto: {contexto}"}
        ],
        temperature=0.2,
        max_tokens=1000,
    )

    return resposta.choices[0].message.content

def main():
    modelo = SentenceTransformer("all-MiniLM-L6-v2")
    cliente = chromadb.PersistentClient(path=Path(__file__).parent / "dados_chroma")
    colecao = cliente.get_or_create_collection(name="man_pages")
    existentes = colecao.get(include=["metadatas"])
    comandos_lidos = {m["comando"] for m in existentes["metadatas"] or []} # se não houver metadatas, retorna um conjunto vazio

    while True:
        # Perguntando o comando que o usuário deseja
        print("="*100)
        comando = input("Digite um comando: ")

        # Verificando se o comando já foi indexado o banco de dados vetorial
        if comando in comandos_lidos:
            print("Comando já indexado, indo para a pergunta.")
        else:
            # ler comando, gerar chunk, gerar embedding, adicionar ao banco de dados vetorial
            texto = ler_comando(comando)
            pedacos = gerar_chunk(texto, 500)
            
            if not texto:
                print("Nenhum conteúdo encontrado para o comando: ", comando)
                continue # continue reinicia o loop while, como não há texto, não adiciona nada ao banco de dados vetorial.

            # Adicionando os pedacos ao banco de dados vetorial
            for i, pedaco in enumerate(pedacos):
                vetor = gerar_embedding(modelo, pedaco)
                colecao.add(
                    ids=[f"{comando}_{i}"],
                    documents=[pedaco],
                    embeddings=[vetor],
                    metadatas=[{"comando": comando}],
                )

            comandos_lidos.add(comando)

        # Perguntando ao usuário o que ele deseja saber.
        print("="*100)
        pergunta = input("Pergunta: ")
        # Gerando o embedding da pergunta
        vetor_pergunta = gerar_embedding(modelo, pergunta)
        # Buscando as informações mais relevantes no banco de dados vetorial
        # Aqui usamos o conceito de similarity search para encontrar as informações mais relevantes. (Similaridade de vetores, Algebra Linear, etc.)
        resultado = colecao.query(
            query_embeddings=[vetor_pergunta],
            n_results=3,
        )
        # Exibindo as informações mais relevantes
        for i, texto in enumerate(resultado["documents"][0]):
            dist = resultado["distances"][0][i]
            print(f"--- hit {i} | distância {dist:.3f} ---")
            print(texto[:300])
            print()
        print("distâncias das embeddings: ", resultado["distances"])

        # Gerar contexto para a pergunta
        contexto = montar_contexto(resultado)
        resposta = perguntar_llm(pergunta, contexto)
        print("="*100)
        print("Resposta usando RAG: ", resposta)


if __name__ == "__main__":
    main()