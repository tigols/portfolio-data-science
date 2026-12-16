"""
Roda perguntas na base Chroma (mesmo modelo/coleção do main),
grava relatório .txt + CSV com hit@5 e MRR.

Uso (na raiz do repo, .venv ativo):
  python projetos/assistente-man/avaliar_perguntas.py
  python projetos/assistente-man/avaliar_perguntas.py --sem-llm
"""

from __future__ import annotations

import argparse
import csv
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
    ("fora", "Como faço deploy de um cluster Kubernetes com Helm?"),
    ("fora", "Como configuro um Dockerfile multi-stage para uma API Node?"),
]

# Três perguntas ambíguas: mais de uma man page conta como acerto (hit@5 / MRR).
PAGINAS_ACEITAS: dict[str, set[str]] = {
    "kill": {"kill", "ps", "top"},
    "ps": {"ps", "top"},
    "top": {"top", "ps"},
}


def paginas_ok(esperado: str) -> set[str]:
    if esperado == "fora":
        return set()
    if esperado in PAGINAS_ACEITAS:
        return {p.lower() for p in PAGINAS_ACEITAS[esperado]}
    return {esperado.lower()}


def hit_at_k(metadatas: list[dict], esperado: str, k: int = 5) -> bool:
    aceitas = paginas_ok(esperado)
    if not aceitas:
        return False
    for meta in metadatas[:k]:
        if meta.get("comando", "").lower() in aceitas:
            return True
    return False


def posicao_primeiro_acerto(metadatas: list[dict], esperado: str) -> int | None:
    aceitas = paginas_ok(esperado)
    if not aceitas:
        return None
    for i, meta in enumerate(metadatas, start=1):
        if meta.get("comando", "").lower() in aceitas:
            return i
    return None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--sem-llm",
        action="store_true",
        help="Só busca + distâncias + hit@5/MRR (mais rápido, sem OpenAI).",
    )
    args = parser.parse_args()

    load_dotenv(PASTA.parents[2] / ".env")

    print("Carregando modelo e Chroma...")
    modelo = SentenceTransformer(MODELO_NOME)
    cliente = chromadb.PersistentClient(path=str(PASTA / "dados_chroma"))
    colecao = cliente.get_or_create_collection(name="man_pages")
    if colecao.count() == 0:
        raise SystemExit("Coleção vazia. Indexe os comandos no main.py (opção I) antes.")

    agora = datetime.now()
    carimbo = agora.strftime("%Y%m%d_%H%M%S")
    linhas_txt: list[str] = []
    linhas_txt.append(f"Relatório RAG — {agora.strftime('%Y-%m-%d %H:%M:%S')}")
    linhas_txt.append(f"Modelo: {MODELO_NOME} | n_results={N_RESULTS} | limiar={LIMIAR}")
    linhas_txt.append(f"Documentos na coleção: {colecao.count()}")
    linhas_txt.append(
        "Páginas aceitas (ambíguas): "
        + "; ".join(f"{k}→{sorted(v)}" for k, v in PAGINAS_ACEITAS.items())
    )
    linhas_txt.append("")

    linhas_csv: list[dict] = []
    hits_inbase: list[int] = []
    rr_inbase: list[float] = []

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
        mrr_i = (1.0 / pos) if pos else 0.0
        acima_limiar = dist > LIMIAR

        if esperado != "fora":
            hits_inbase.append(1 if acertou_hit else 0)
            rr_inbase.append(mrr_i)

        if args.sem_llm or acima_limiar:
            status_llm = "não chamada (limiar)" if acima_limiar else "pulada (--sem-llm)"
            trecho_llm = ""
        else:
            contexto = montar_contexto(resultado)
            texto_llm = perguntar_llm(pergunta, contexto) or ""
            recusou = (
                "não tenho informações" in texto_llm.lower()
                or "não tem informações" in texto_llm.lower()
            )
            status_llm = "recusou / sem info" if recusou else "respondeu"
            trecho_llm = texto_llm.strip()

        dist_br = f"{dist:.2f}".replace(".", ",")
        if esperado == "fora":
            hit_txt = "fora da base"
        else:
            hit_txt = "hit@5 sim" if acertou_hit else "hit@5 não"
        pos_txt = f"pos={pos}" if pos else "pos=-"
        linha = (
            f"{i}. {esperado} - {dist_br} - 1º={primeiro} - {hit_txt} - {pos_txt} "
            f"- MRR_i={mrr_i:.3f} - limiar={'bloqueou' if acima_limiar else 'ok'} "
            f"- LLM: {status_llm}"
        )
        linhas_txt.append(linha)
        linhas_txt.append(f"   pergunta: {pergunta}")
        if trecho_llm:
            linhas_txt.append(f"   llm: {trecho_llm}")
        linhas_txt.append("")

        linhas_csv.append(
            {
                "id": i,
                "esperado": esperado,
                "pergunta": pergunta,
                "dist_1": round(dist, 4),
                "primeiro_hit": primeiro,
                "hit_at_5": "" if esperado == "fora" else int(acertou_hit),
                "posicao": pos if pos else "",
                "mrr_i": "" if esperado == "fora" else round(mrr_i, 4),
                "limiar_bloqueou": int(acima_limiar),
                "status_llm": status_llm,
                "nota_0a2": "",  # preenchimento manual depois, se quiser
            }
        )

    n = len(hits_inbase)
    hit5 = sum(hits_inbase) / n if n else 0.0
    mrr = sum(rr_inbase) / n if n else 0.0

    resumo = [
        "=== Resumo (só perguntas dentro da base) ===",
        f"n = {n}",
        f"hit@5 = {sum(hits_inbase)}/{n} = {hit5:.3f}",
        f"MRR   = {mrr:.3f}",
        "Ambíguas com páginas extras: " + ", ".join(sorted(PAGINAS_ACEITAS)),
    ]
    linhas_txt.extend(resumo)

    saida_txt = PASTA / f"relatorio_avaliacao_{carimbo}.txt"
    saida_csv = PASTA / f"metricas_avaliacao_{carimbo}.csv"
    saida_csv_fix = PASTA / "metricas_avaliacao.csv"

    saida_txt.write_text("\n".join(linhas_txt), encoding="utf-8")

    campos = [
        "id",
        "esperado",
        "pergunta",
        "dist_1",
        "primeiro_hit",
        "hit_at_5",
        "posicao",
        "mrr_i",
        "limiar_bloqueou",
        "status_llm",
        "nota_0a2",
    ]
    with saida_csv.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=campos)
        w.writeheader()
        w.writerows(linhas_csv)
        w.writerow({})
        w.writerow(
            {
                "id": "RESUMO",
                "esperado": "in_base",
                "pergunta": "",
                "dist_1": "",
                "primeiro_hit": "",
                "hit_at_5": round(hit5, 4),
                "posicao": "",
                "mrr_i": round(mrr, 4),
                "limiar_bloqueou": "",
                "status_llm": f"n={n}",
                "nota_0a2": "",
            }
        )
    saida_csv_fix.write_text(saida_csv.read_text(encoding="utf-8"), encoding="utf-8")

    print("\n".join(resumo))
    print(f"\nTXT: {saida_txt}")
    print(f"CSV: {saida_csv}")
    print(f"CSV (latest): {saida_csv_fix}")


if __name__ == "__main__":
    main()
