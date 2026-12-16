"""Publica no Instagram pela API oficial (Instagram API com login do Instagram).

Uso:
  python publicar.py verificar            -> testa o token e mostra a conta conectada
  python publicar.py publicar <pasta>     -> publica a peça da pasta (só se meta.json tiver "aprovado": true)

meta.json da peça:
  {"tipo": "carrossel" | "reels" | "imagem", "aprovado": false,
   "legenda": "...", "midias": ["01.png", "02.png"]}   # nomes relativos a MEDIA_BASE_URL/<pasta>/
As mídias precisam estar acessíveis em MEDIA_BASE_URL/<nome-da-pasta>/<arquivo>.
"""
import json, os, sys, time
from pathlib import Path
import requests
try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = lambda *a, **k: None

RAIZ = Path(__file__).resolve().parent.parent
load_dotenv(RAIZ / "00_config" / ".env")
VER = os.getenv("IG_API_VERSION", "v23.0")
TOKEN = os.getenv("IG_ACCESS_TOKEN", "")
# Token do login unificado / usuário do sistema começa com "EAA" e usa graph.facebook.com;
# token do login do Instagram começa com "IG" e usa graph.instagram.com.
HOST = "graph.instagram.com" if TOKEN.startswith("IG") else "graph.facebook.com"
API = f"https://{HOST}/{VER}"
USER = os.getenv("IG_USER_ID", "")
BASE = os.getenv("MEDIA_BASE_URL", "").rstrip("/")


def chamar(metodo, caminho, **params):
    params["access_token"] = TOKEN
    r = requests.request(metodo, f"{API}/{caminho}", data=params if metodo == "POST" else None,
                         params=params if metodo == "GET" else None, timeout=60)
    d = r.json()
    if "error" in d:
        raise SystemExit(f"Erro da API: {d['error'].get('message')}")
    return d


def esperar(container_id):
    for _ in range(60):
        st = chamar("GET", container_id, fields="status_code")["status_code"]
        if st == "FINISHED":
            return
        if st in ("ERROR", "EXPIRED"):
            raise SystemExit(f"Mídia {container_id} falhou: {st}")
        time.sleep(5)
    raise SystemExit("Tempo esgotado processando a mídia")


def verificar():
    if not TOKEN:
        raise SystemExit("Falta IG_ACCESS_TOKEN em 00_config/.env")
    alvo = "me" if HOST == "graph.instagram.com" else USER
    d = chamar("GET", alvo, fields="id,username,followers_count,media_count")
    print(json.dumps(d, indent=2, ensure_ascii=False))


def publicar(pasta: Path):
    meta = json.loads((pasta / "meta.json").read_text(encoding="utf-8"))
    if meta.get("aprovado") is not True:
        raise SystemExit("Peça não aprovada (meta.json 'aprovado' precisa ser true). Nada publicado.")
    urls = [f"{BASE}/{pasta.name}/{m}" for m in meta["midias"]]
    tipo, legenda = meta["tipo"], meta.get("legenda", "")
    if tipo == "carrossel":
        filhos = [chamar("POST", f"{USER}/media", image_url=u, is_carousel_item="true")["id"] for u in urls]
        for f in filhos:
            esperar(f)
        cid = chamar("POST", f"{USER}/media", media_type="CAROUSEL", children=",".join(filhos), caption=legenda, is_ai_generated="true")["id"]
    elif tipo == "reels":
        cid = chamar("POST", f"{USER}/media", media_type="REELS", video_url=urls[0], caption=legenda, is_ai_generated="true",
                     **({"cover_url": f"{BASE}/{pasta.name}/{meta['capa']}"} if meta.get("capa") else {}))["id"]
    else:
        cid = chamar("POST", f"{USER}/media", image_url=urls[0], caption=legenda, is_ai_generated="true")["id"]
    esperar(cid)
    post = chamar("POST", f"{USER}/media_publish", creation_id=cid)
    meta["publicado_id"] = post["id"]
    meta["publicado_em"] = time.strftime("%Y-%m-%d %H:%M")
    (pasta / "meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Publicado: {post['id']}")


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "verificar":
        verificar()
    elif len(sys.argv) == 3 and sys.argv[1] == "publicar":
        publicar(Path(sys.argv[2]))
    else:
        sys.exit(__doc__)
