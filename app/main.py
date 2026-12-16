import json
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Query
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from qdrant_client import QdrantClient

from app.config import BAIDU_TONGJI_ID, COLLECTION, QDRANT_PATH, VOCAB_PATH
from app.encoder import load_encoder
from app.retrieval import EmojiSearch

ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT / "app" / "static"
TONGJI_PLACEHOLDER = "<!-- baidu-tongji -->"
TONGJI_SNIPPET = """<script>
var _hmt = _hmt || [];
(function () {
  var hm = document.createElement("script");
  hm.src = "https://hm.baidu.com/hm.js?__SITE_ID__";
  var s = document.getElementsByTagName("script")[0];
  s.parentNode.insertBefore(hm, s);
})();
</script>"""
TONGJI_SCRIPT = (
    TONGJI_SNIPPET.replace("__SITE_ID__", BAIDU_TONGJI_ID)
    if re.fullmatch(r"[0-9A-Za-z]+", BAIDU_TONGJI_ID)
    else ""
)


def create_client() -> QdrantClient:
    url = os.getenv("QDRANT_URL")
    if url:
        return QdrantClient(url=url)
    return QdrantClient(path=str(QDRANT_PATH))


@asynccontextmanager
async def lifespan(app: FastAPI):
    vocab = json.loads(VOCAB_PATH.read_text(encoding="utf-8"))
    encoder = load_encoder()
    client = create_client()
    app.state.search = EmojiSearch(client, encoder, vocab, COLLECTION)
    yield
    client.close()


app = FastAPI(title="Emoji Semantic Search", lifespan=lifespan)


@app.middleware("http")
async def cache_headers(request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path == "/":
        response.headers["Cache-Control"] = "no-store"
    elif path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    elif path.startswith("/static/"):
        # Revalidate on every load so an updated shell never pairs with stale JS.
        response.headers["Cache-Control"] = "no-cache"
    return response


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "collection": COLLECTION,
        "documents": app.state.search.client.count(COLLECTION).count,
    }


@app.get("/api/search")
def search(
    q: str = Query(..., min_length=1, max_length=100),
    limit: int = Query(20, ge=1, le=50),
):
    hits = app.state.search.search(q, limit=limit)
    return {
        "query": q,
        "results": [
            {
                "emoji": hit["payload"]["emoji"],
                "label": hit["payload"]["label"],
                "hexcode": hit["payload"]["hexcode"],
                "tags": hit["payload"].get("tags", []),
                "description": hit["payload"].get("description", ""),
                "group": hit["payload"].get("group_name"),
                "variants": hit["payload"].get("variants", []),
                "score": round(hit["score"], 6),
            }
            for hit in hits
        ],
    }


@app.get("/", include_in_schema=False)
def index():
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    return HTMLResponse(html.replace(TONGJI_PLACEHOLDER, TONGJI_SCRIPT))


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
