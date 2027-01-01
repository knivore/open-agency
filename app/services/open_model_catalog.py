"""Read public metadata through fixed Hugging Face endpoints. No local data leaves the harness."""
from __future__ import annotations

import asyncio
import re

import httpx

PUBLISHERS = ("Qwen", "unsloth", "bartowski")
LICENSES = {"apache-2.0", "mit", "bsd-3-clause", "bsd-2-clause"}
QUANT = "Q4_K_M"
HUB = "https://huggingface.co"


def _eligible(author, row):
    if not isinstance(row, dict) or row.get("private") or row.get("gated") or row.get("disabled"):
        return False
    name = row.get("id", "")
    if not isinstance(name, str) or not re.fullmatch(re.escape(author) + r"/[A-Za-z0-9][A-Za-z0-9._-]{1,105}-GGUF", name):
        return False
    if not re.search(r"(?:qwen|nemotron|mistral|ministral|granite|olmo|smollm|deepseek|phi-?|instruct|chat)", name, re.I):
        return False
    if ".." in name or re.search("embed|rerank|abliterat|uncensor|audio|diffusion|reward|guard|base-gguf|ocr|medground|image|flux", name, re.I):
        return False
    card = row.get("cardData")
    license_id = card.get("license") if isinstance(card, dict) else None
    if not isinstance(license_id, str) or license_id not in LICENSES:
        return False
    if row.get("pipeline_tag") not in ("text-generation", "image-text-to-text"):
        return False
    # A single standard quantization avoids ambiguous split files and auxiliary weights.
    files = [f.get("rfilename") for f in row.get("siblings") or [] if isinstance(f, dict)]
    return any(isinstance(f, str) and "/" not in f and f.lower().endswith("q4_k_m.gguf") for f in files)


async def manifest(http, repo):
    if not re.fullmatch(r"(?:Qwen|unsloth|bartowski)/[A-Za-z0-9][A-Za-z0-9._-]{1,105}-GGUF", repo) or ".." in repo:
        raise ValueError("Unexpected model source")
    reply = await http.get(f"{HUB}/v2/{repo}/manifests/{QUANT}")
    reply.raise_for_status()
    layers = reply.json()["layers"]
    if not layers or len(layers) > 20 or any(type(r.get("size")) is not int or r["size"] < 0 for r in layers):
        raise ValueError("Invalid layer sizes")
    weights = [r for r in layers if r.get("mediaType") == "application/vnd.ollama.image.model"]
    if len(weights) != 1 or not re.fullmatch("sha256:[a-f0-9]{64}", weights[0]["digest"]):
        raise ValueError("Missing model identity")
    return {"size": sum(r["size"] for r in layers), "weight": weights[0]["digest"][7:]}


async def discover(http, limit):
    async def recent(author):
        reply = await http.get(HUB + "/api/models", params={"author": author, "filter": "gguf",
            "sort": "lastModified", "direction": -1, "limit": 36, "full": "true", "cardData": "true"})
        reply.raise_for_status()
        return [r for r in reply.json() if _eligible(author, r)][:6]

    pages = await asyncio.gather(*(recent(a) for a in PUBLISHERS), return_exceptions=True)
    rows = [r for page in pages if isinstance(page, list) for r in page]
    if not rows and any(isinstance(p, Exception) for p in pages):
        raise ValueError("Catalog unavailable")
    slots = asyncio.Semaphore(4)

    async def candidate(row):
        async with slots:
            entry = await manifest(http, row["id"])
        return {**entry, "name": "hf.co/" + row["id"] + ":" + QUANT, "repo": row["id"],
                "license": row["cardData"]["license"], "source": "hub",
                "modified": str(row.get("lastModified", ""))[:30]}

    results = await asyncio.gather(*(candidate(row) for row in rows), return_exceptions=True)
    if results and not any(isinstance(r, dict) for r in results):
        raise ValueError("No verified manifests")
    unique = {}
    for item in sorted((r for r in results if isinstance(r, dict)), key=lambda r: r["modified"], reverse=True):
        if 0 < item["size"] <= limit:
            unique.setdefault(item["weight"], item)
    return list(unique.values())[:8]


async def pull(http, local_url, candidate, reserve):
    # Revalidate mutable tags immediately before spending any download allowance.
    async with httpx.AsyncClient(timeout=12, follow_redirects=False, trust_env=False) as hub:
        current = await manifest(hub, candidate["repo"])
    if any(candidate[key] != current[key] for key in ("weight", "size")):
        raise ValueError("Manifest changed")
    await reserve(candidate["size"])
    reply = await http.post(local_url + "/api/pull", json={"model": candidate["name"], "stream": False}, timeout=1200)
    reply.raise_for_status()
    if reply.json().get("status") != "success":
        raise ValueError("Download incomplete")
    # A changed registry tag or an unexpected blob can never enter a benchmark.
    show = await http.post(local_url + "/api/show", json={"model": candidate["name"]})
    show.raise_for_status()
    model_file = show.json().get("modelfile", "")
    if not re.search(r"(?mi)^FROM [^\r\n]*sha256[-:]" + candidate["weight"] + r"\s*$", model_file):
        raise ValueError("Weight identity changed")
