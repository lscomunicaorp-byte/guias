"""Agendador na nuvem (GitHub Actions) do @leandrocabeca.ia.

Fila:   ramo `fila` deste repositório (checkout em ./fila): <pasta>/meta.json
Mídias: release em rascunho `fila-midia` (privada): assets "<pasta>__<arquivo>"
Publica 1 post vencido por execução (aprovado + manychat_ok + publicar_em <= agora em São Paulo, sem publicado_id):
baixa as mídias → copia para midia/<pasta> no main → push → espera ficar público → publica → limpa.
Env: IG_ACCESS_TOKEN, IG_USER_ID, GH_TOKEN, GITHUB_REPOSITORY.
"""
import json, os, subprocess, sys, time, urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

RAIZ = Path.cwd()                      # checkout do main
FILA = RAIZ / "fila"                   # checkout do ramo fila
BASE = "https://lscomunicaorp-byte.github.io/guias"
REPO = os.environ.get("GITHUB_REPOSITORY", "lscomunicaorp-byte/guias")
GH = {"Authorization": f"Bearer {os.environ['GH_TOKEN']}", "Accept": "application/vnd.github+json"}
TAG = "fila-midia"
TZ = ZoneInfo("America/Sao_Paulo")
os.environ.setdefault("MEDIA_BASE_URL", f"{BASE}/midia")
sys.path.insert(0, str(RAIZ / "robo"))


def agora():
    return datetime.now(TZ)


def log(msg):
    linha = f"{agora():%Y-%m-%d %H:%M:%S} {msg}"
    print(linha, flush=True)
    with open(FILA / "_log.txt", "a", encoding="utf-8") as f:
        f.write(linha + "\n")


def git(*args, cwd=RAIZ, tentativas=3):
    for n in range(1, tentativas + 1):
        r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
        if r.returncode == 0 or (args[0] == "commit" and "nothing to commit" in r.stdout + r.stderr):
            return
        print(f"git {args} falhou ({n}): {r.stderr or r.stdout}", flush=True)
        if args[0] == "push":
            subprocess.run(["git", "pull", "--rebase", "-q"], cwd=cwd)
        time.sleep(10)
    raise RuntimeError(f"git {args[0]} falhou: {r.stderr or r.stdout}")


def no_ar(url, tentativas=40):
    for _ in range(tentativas):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=20) as r:
                if r.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(15)
    return False


def release():
    for rel in requests.get(f"https://api.github.com/repos/{REPO}/releases?per_page=100", headers=GH, timeout=60).json():
        if rel.get("tag_name") == TAG:
            return rel
    raise RuntimeError("release fila-midia não encontrada")


def assets(rel, pasta):
    out, page = [], 1
    while True:
        lote = requests.get(f"https://api.github.com/repos/{REPO}/releases/{rel['id']}/assets?per_page=100&page={page}",
                            headers=GH, timeout=60).json()
        out += [a for a in lote if a["name"].startswith(pasta + "__")]
        if len(lote) < 100:
            return out
        page += 1


def proximo():
    ag = agora().replace(tzinfo=None)
    cands = []
    for m in FILA.glob("*/meta.json"):
        d = json.loads(m.read_text(encoding="utf-8"))
        if d.get("aprovado") is True and d.get("manychat_ok") is True and d.get("publicar_em") and not d.get("publicado_id"):
            q = datetime.strptime(d["publicar_em"], "%Y-%m-%d %H:%M")
            if q <= ag:
                cands.append((q, m.parent, d))
    return sorted(cands, key=lambda x: x[0])[0] if cands else None


def salvar_fila(msg):
    git("add", "-A", cwd=FILA); git("commit", "-qm", msg, cwd=FILA); git("push", "-q", cwd=FILA)


def main():
    item = proximo()
    if not item:
        print("nada vencido", flush=True)
        return
    quando, pasta, meta = item
    log(f"publicando {pasta.name} (agendado {quando:%d/%m %H:%M})")
    if meta.get("guia") and not no_ar(f"{BASE}/guias/{Path(meta['guia']).name}", tentativas=3):
        log(f"ADIADO {pasta.name}: guia fora do ar"); salvar_fila(f"log {pasta.name}"); return
    rel = release()
    lista = assets(rel, pasta.name)
    nomes = meta["midias"] + ([meta["capa"]] if meta.get("capa") else [])
    destino = RAIZ / "midia" / pasta.name
    destino.mkdir(parents=True, exist_ok=True)
    por_nome = {a["name"].split("__", 1)[1]: a for a in lista}
    for nome in nomes:
        a = por_nome.get(nome)
        if not a:
            log(f"ERRO {pasta.name}: mídia {nome} não está na release"); salvar_fila(f"log {pasta.name}"); return
        r = requests.get(a["url"], headers={**GH, "Accept": "application/octet-stream"}, timeout=600)
        r.raise_for_status()
        (destino / nome).write_bytes(r.content)
    git("add", f"midia/{pasta.name}"); git("commit", "-qm", f"Mídia temporária: {pasta.name}"); git("push", "-q")
    # push feito pelo bot pode não disparar o build do Pages: pede o build explicitamente
    requests.post(f"https://api.github.com/repos/{REPO}/pages/builds", headers=GH, timeout=60)
    for nome in nomes:
        if not no_ar(f"{BASE}/midia/{pasta.name}/{nome}"):
            log(f"ERRO {pasta.name}: mídia não ficou pública ({nome})"); salvar_fila(f"log {pasta.name}"); return
    import publicar
    publicar.publicar(pasta)
    meta = json.loads((pasta / "meta.json").read_text(encoding="utf-8"))
    log(f"OK {pasta.name} -> id {meta.get('publicado_id')}")
    salvar_fila(f"Publicado: {pasta.name}")
    try:
        git("rm", "-q", "-r", f"midia/{pasta.name}"); git("commit", "-qm", f"Remove mídia: {pasta.name}"); git("push", "-q")
        for a in lista:
            requests.delete(f"https://api.github.com/repos/{REPO}/releases/assets/{a['id']}", headers=GH, timeout=60)
    except Exception as e:
        log(f"AVISO limpeza de {pasta.name} falhou (o post já saiu): {e}"); salvar_fila(f"log {pasta.name}")


if __name__ == "__main__":
    try:
        main()
    except SystemExit as e:
        log(f"ERRO: {e}"); salvar_fila("log erro"); sys.exit(1)
    except Exception as e:
        log(f"ERRO inesperado: {e!r}"); salvar_fila("log erro"); sys.exit(1)
