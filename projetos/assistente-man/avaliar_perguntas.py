"""
Roda perguntas na base Chroma (mesmo modelo/coleção do main) e grava um relatório .txt.

Uso (na raiz do repo, .venv ativo):
  python projetos/assistente-man/avaliar_perguntas.py
  python projetos/assistente-man/avaliar_perguntas.py --sem-llm

Edite a lista PERGUNTAS abaixo se o texto da avaliação for outro.
"""

from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from sentence_transformers import SentenceTransformer
import chromadb

from main import gerar_embedding, montar_contexto, perguntar_llm

PASTA = Path(__file__).resolve().parent
LIMIAR = 20.0
N_RESULTS = 5
MODELO_NOME = "paraphrase-multilingual-MiniLM-L12-v2"

# (comando_esperado, pergunta)
# Troque os textos se a prova usar enunciados diferentes.
PERGUNTAS: list[tuple[str, str]] = [
    ("ls", "Como listo os arquivos de uma pasta, inclusive os ocultos?"),
    ("which", "Como descubro a localização do executável de um comando instalado no sistema?"),
    ("grep", "Como procuro uma palavra ou expressão específica dentro de vários arquivos de texto, incluindo subdiretórios?"),
    ("man", "Como abro o manual de um comando no terminal?"),
    ("systemctl", "Como vejo o status de um serviço do systemd e reinicio esse serviço?"),
    ("cp", "Como copio um arquivo ou uma pasta inteira para outro lugar?"),
    ("mv", "Como renomeio ou movo um arquivo de um diretório para outro?"),
    ("pwd", "Como descubro em qual diretório estou no momento?"),
    ("df", "Como vejo o espaço em disco disponível nas partições?"),
    ("chmod", "Como altero as permissões de leitura, escrita e execução de um arquivo?"),
    ("rm", "Como apago um arquivo ou uma pasta com todo o conteúdo?"),
    ("sudo", "Como executo um comando com privilégios de administrador?"),
    ("ss", "Como listo conexões de rede e portas em escuta na máquina?"),
    ("kill", "Como encerro um processo pelo número de identificação (PID)?"),
    ("top", "Como vejo em tempo real quais processos mais usam CPU e memória?"),
    ("find", "Como encontro arquivos pelo nome a partir de um diretório, inclusive em subpastas?"),
    ("ps", "Como listo os processos em execução e vejo o PID de cada um?"),
    ("bash", "O que é o bash e para que serve no Linux?"),
    ("chown", "Como mudo o dono e o grupo de um arquivo?"),
    ("du", "Como vejo quanto espaço cada pasta está ocupando no disco?"),
    # fora da base (ajuste se esses comandos estiverem indexados)
    ("fora", "Como faço deploy de um cluster Kubernetes com Helm?"),
    ("fora", "Como configuro um Dockerfile multi-stage para uma API Node?"),
]


def hit_at_k(metadatas: list[dict], esperado: str, k: int = 5) -> bool:
    if esperado == "fora":
        return False
    esperados = {esperado.lower()}
    for meta in metadatas[:k]:
        if meta.get("comando", "").lower() in esperados:
            return True
    return False


def posicao_primeiro_acerto(metadatas: list[dict], esperado: str) -> int | None:
    if esperado == "fora":
        return None
    for i, meta in enumerate(metadatas, start=1):
        if meta.get("comando", "").lower() == esperado.lower():
            return i
    return None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--sem-llm",
        action="store_true",
        help="Só busca + distâncias + hit@5 (mais rápido, sem OpenAI).",
    )
    args = parser.parse_args()

    load_dotenv(PASTA.parents[2] / ".env")  # raiz do repo

    print("Carregando modelo e Chroma...")
    modelo = SentenceTransformer(MODELO_NOME)
    cliente = chromadb.PersistentClient(path=str(PASTA / "dados_chroma"))
    colecao = cliente.get_or_create_collection(name="man_pages")
    if colecao.count() == 0:
        raise SystemExit("Coleção vazia. Indexe os comandos no main.py (opção I) antes.")

    linhas: list[str] = []
    agora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    linhas.append(f"Relatório RAG — {agora}")
    linhas.append(f"Modelo: {MODELO_NOME} | n_results={N_RESULTS} | limiar={LIMIAR}")
    linhas.append(f"Documentos na coleção: {colecao.count()}")
    linhas.append("")

    for i, (esperado, pergunta) in enumerate(PERGUNTAS, start=1):
        print(f"[{i}/{len(PERGUNTAS)}] esperado={esperado}")
        resultado = colecao.query(
            query_embeddings=[gerar_embedding(modelo, pergunta)],
            n_results=N_RESULTS,
        )
        dist = float(resultado["distances"][0][0])
        metas = resultado["metadatas"][0]
        primeiro = metas[0].get("comando", "?")
        acertou_hit = hit_at_k(metas, esperado, k=N_RESULTS)
        pos = posicao_primeiro_acerto(metas, esperado)
        acima_limiar = dist > LIMIAR

        if args.sem_llm or acima_limiar:
            status_llm = "não chamada (limiar)" if acima_limiar else "pulada (--sem-llm)"
            trecho_llm = ""
        else:
            contexto = montar_contexto(resultado)
            texto_llm = perguntar_llm(pergunta, contexto) or ""
            recusou = "não tenho informações" in texto_llm.lower() or "não tem informações" in texto_llm.lower()
            status_llm = "recusou / sem info" if recusou else "respondeu"
            trecho_llm = texto_llm.strip()

        # formato parecido com o que você mandou + extras úteis
        dist_br = f"{dist:.2f}".replace(".", ",")
        hit_txt = "hit@5 sim" if acertou_hit else "hit@5 não"
        if esperado == "fora":
            hit_txt = "fora da base"
        pos_txt = f"pos={pos}" if pos else "pos=-"
        linha = (
            f"{i}. {esperado} - {dist_br} - 1º={primeiro} - {hit_txt} - {pos_txt} "
            f"- limiar={'bloqueou' if acima_limiar else 'ok'} - LLM: {status_llm}"
        )
        linhas.append(linha)
        linhas.append(f"   pergunta: {pergunta}")
        if trecho_llm:
            linhas.append(f"   llm: {trecho_llm}")
        linhas.append("")

    saida = PASTA / f"relatorio_avaliacao_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
    saida.write_text("\n".join(linhas), encoding="utf-8")
    print(f"\nSalvo em: {saida}")
    print("\n".join(linhas))


if __name__ == "__main__":
    main()
