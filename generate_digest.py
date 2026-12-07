#!/usr/bin/env python3
"""Digest semanal de artículos científicos por áreas OCDE FORD.

Fuentes (todas gratuitas, con topes por ejecución para no saturarlas):
  Descubrimiento
  * OpenAlex          -> artículos (fuentes core) y preprints/working papers por field
  * arXiv             -> preprints por categoría
  * Europe PMC        -> ensayos clínicos y metaanálisis indexados en PubMed (MED) + MeSH
  * bioRxiv/medRxiv   -> preprints de biología y salud (API oficial)
  Enriquecimiento (solo trabajos con DOI)
  * Semantic Scholar  -> TL;DR (endpoint batch)
  * Unpaywall         -> enlace al PDF de acceso abierto
  * OpenCitations     -> conteo de citas abiertas (valida el ranking de OpenAlex)
  * Crossref          -> respaldo de metadatos cuando faltan autores, revista o resumen

Salida: docs/index.html, docs/archive/<fecha>.html, docs/data/<fecha>.json, docs/digest.md
"""
from __future__ import annotations

import json
import logging
import os
import re
import sys
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests
from jinja2 import Environment, FileSystemLoader, select_autoescape

import config as C

log = logging.getLogger("digest")
SESSION = requests.Session()
SESSION.headers["User-Agent"] = C.USER_AGENT


# ---------------------------------------------------------------- utilidades
def get(url: str, *, params=None, retries: int = 4, timeout: int = 40, **kw) -> requests.Response:
    """GET con backoff exponencial ante 429/5xx."""
    for i in range(retries):
        r = SESSION.get(url, params=params, timeout=timeout, **kw)
        if r.status_code == 429 or r.status_code >= 500:
            wait = 2 ** i * 3
            log.warning("%s -> %s, reintento en %ss", url, r.status_code, wait)
            time.sleep(wait)
            continue
        r.raise_for_status()
        return r
    r.raise_for_status()
    return r


def load_cache() -> dict:
    p = Path(C.CACHE_FILE)
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {"seen": {}, "tldr": {}}


def norm_doi(doi: str | None) -> str:
    return re.sub(r"^https?://(dx\.)?doi\.org/", "", (doi or "").strip(), flags=re.I).lower()


def paper(**kw) -> dict:
    """Registro normalizado común a todas las fuentes."""
    base = {"id": "", "source": "", "title": "", "authors": "", "date": "", "venue": "—", "url": "",
            "doi": "", "label": "Artículo", "field": "", "subfield": "", "topic": "", "abstract": "",
            "citations": 0, "oc_citations": None, "oa": False, "pdf": "", "tldr": "", "tags": []}
    base.update(kw)
    base["doi"] = norm_doi(base["doi"])
    return base


def save_cache(cache: dict) -> None:
    # Purga: se olvidan IDs vistos hace más de 60 días
    limit = (date.today() - timedelta(days=60)).isoformat()
    cache["seen"] = {k: v for k, v in cache["seen"].items() if v >= limit}
    Path(C.CACHE_FILE).parent.mkdir(parents=True, exist_ok=True)
    Path(C.CACHE_FILE).write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")


def rebuild_abstract(inv: dict | None) -> str:
    """OpenAlex entrega el abstract como índice invertido {palabra: [posiciones]}."""
    if not inv:
        return ""
    pos = {i: w for w, idxs in inv.items() for i in idxs}
    return " ".join(pos[i] for i in sorted(pos))


def shorten(text: str, n: int = 420) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text if len(text) <= n else text[: n].rsplit(" ", 1)[0] + "…"


def label_for(work: dict) -> str:
    """Etiqueta el tipo de publicación (preprint / working paper / artículo)."""
    src = ((work.get("primary_location") or {}).get("source") or {})
    name = (src.get("display_name") or "").lower()
    if "ssrn" in name:
        return "Working paper (SSRN)"
    if work.get("type") == "preprint" or src.get("type") == "repository":
        return "Preprint"
    return "Artículo"


# ---------------------------------------------------------------- OpenAlex
OA_SELECT = ("id,doi,title,publication_date,type,authorships,primary_location,"
             "primary_topic,abstract_inverted_index,cited_by_count,open_access,best_oa_location,language")


def _openalex_query(area: dict, since: date, until: date, extra: list[str]) -> list[dict]:
    filters = [
        "primary_topic.field.id:" + "|".join(str(f) for f in area["fields"]),
        f"from_publication_date:{since.isoformat()}",
        f"to_publication_date:{until.isoformat()}",
        "has_abstract:true",
        "language:" + "|".join(C.LANGUAGES),
        *[f"primary_topic.subfield.id:!{s}" for s in C.EXCLUDED_SUBFIELDS],
        *extra,
    ]
    params = {
        "filter": ",".join(filters),
        # Un trabajo de 1 semana tiene pocas citas, pero son la mejor señal
        # temprana gratuita (muchos ya circulaban como preprint).
        "sort": "cited_by_count:desc",
        "per_page": 50,
        "select": OA_SELECT,
    }
    if C.OPENALEX_API_KEY:
        params["api_key"] = C.OPENALEX_API_KEY
    return get("https://api.openalex.org/works", params=params).json().get("results", [])


def normalize_openalex(w: dict) -> dict | None:
    if not w.get("title") or not w.get("authorships"):
        return None
    loc = w.get("primary_location") or {}
    src = loc.get("source") or {}
    topic = w.get("primary_topic") or {}
    names = [a["author"]["display_name"] for a in w["authorships"]]
    doi = (w.get("doi") or "").replace("https://doi.org/", "")
    best = w.get("best_oa_location") or {}
    return paper(
        id=w["id"].rsplit("/", 1)[-1], source="OpenAlex", title=w["title"],
        authors=", ".join(names[:4]) + (", et al." if len(names) > 4 else ""),
        date=w.get("publication_date"), venue=src.get("display_name") or "—",
        url=w.get("doi") or loc.get("landing_page_url") or w["id"], doi=doi,
        label=label_for(w),
        field=(topic.get("field") or {}).get("display_name", ""),
        subfield=(topic.get("subfield") or {}).get("display_name", ""),
        topic=topic.get("display_name", ""),
        abstract=shorten(rebuild_abstract(w.get("abstract_inverted_index"))),
        citations=w.get("cited_by_count", 0),
        oa=(w.get("open_access") or {}).get("is_oa", False),
        pdf=best.get("pdf_url") or "",
    )


def fetch_openalex(area_key: str, area: dict, since: date, until: date) -> tuple[list[dict], list[dict]]:
    """Devuelve (artículos de fuentes core, preprints/working papers)."""
    extra = ["type:article|review"]
    if C.ONLY_CORE_SOURCES:
        extra.append("primary_location.source.is_core:true")
    articles = [p for w in _openalex_query(area, since, until, extra) if (p := normalize_openalex(w))]
    preprints = []
    if C.PER_AREA_PREPRINTS > 0:
        rx = re.compile(C.PREPRINT_SERVERS, re.I)
        for w in _openalex_query(area, since, until, ["type:preprint"]):
            p = normalize_openalex(w)
            if p and rx.search(p["venue"]):
                preprints.append(p)
    log.info("OpenAlex %-12s %d artículos, %d preprints", area_key, len(articles), len(preprints))
    return articles, preprints


# ---------------------------------------------------------------- arXiv
ATOM = {"a": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}


SINGLE_ARCHIVES = {"hep-th", "hep-ph", "gr-qc", "quant-ph", "nucl-th", "math-ph"}


def arxiv_cat(c: str) -> str:
    """'cs' -> cat:cs.*  |  'cs.CY' / 'quant-ph' -> cat exacta."""
    return f"cat:{c}" if "." in c or c in SINGLE_ARCHIVES else f"cat:{c}.*"


def fetch_arxiv(area_key: str, cats: list[str], since: date, n: int) -> list[dict]:
    if not cats or n <= 0:
        return []
    q = " OR ".join(arxiv_cat(c) for c in cats)
    params = {"search_query": q, "sortBy": "submittedDate", "sortOrder": "descending",
              "max_results": n * 4}
    time.sleep(3)  # cortesía: arXiv pide 1 request cada 3 s
    root = ET.fromstring(get("https://export.arxiv.org/api/query", params=params).content)
    out = []
    for e in root.findall("a:entry", ATOM):
        published = e.findtext("a:published", "", ATOM)[:10]
        if published and published < since.isoformat():
            continue
        aid = e.findtext("a:id", "", ATOM).rsplit("/abs/", 1)[-1]
        names = [a.findtext("a:name", "", ATOM) for a in e.findall("a:author", ATOM)]
        prim = e.find("arxiv:primary_category", ATOM)
        out.append(paper(
            id="arXiv:" + aid.split("v")[0], source="arXiv",
            title=re.sub(r"\s+", " ", e.findtext("a:title", "", ATOM)).strip(),
            authors=", ".join(names[:4]) + (", et al." if len(names) > 4 else ""),
            date=published, venue="arXiv " + (prim.get("term") if prim is not None else ""),
            url=f"https://arxiv.org/abs/{aid}", doi=e.findtext("arxiv:doi", "", ATOM) or "",
            arxiv_id=aid.split("v")[0], label="Preprint",
            topic=prim.get("term") if prim is not None else "",
            abstract=shorten(e.findtext("a:summary", "", ATOM)), oa=True,
            pdf=f"https://arxiv.org/pdf/{aid}",
        ))
        if len(out) >= n:
            break
    log.info("arXiv    %-12s %d resultados", area_key, len(out))
    return out


# ---------------------------------------------------------------- Europe PMC
def fetch_europepmc(since: date, until: date, n: int) -> list[dict]:
    """Ensayos clínicos / metaanálisis de la semana en PubMed vía Europe PMC.

    Ordenar por citas en el servidor es lento sobre rangos grandes, así que se
    trae una página 'lite' y se ordena localmente; luego se piden MeSH y resumen
    solo de los n elegidos (n llamadas).
    """
    if n <= 0:
        return []
    types = " OR ".join(f'PUB_TYPE:"{t}"' for t in C.EUROPEPMC_PUB_TYPES)
    q = f"FIRST_PDATE:[{since.isoformat()} TO {until.isoformat()}] AND SRC:MED AND HAS_ABSTRACT:y AND ({types})"
    base = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
    # Europe PMC tarda ~35 s en esta consulta: timeout amplio y pocos reintentos
    lite = get(base, params={"query": q, "resultType": "lite", "pageSize": 1000, "format": "json"},
               timeout=120, retries=2).json()
    rows = sorted(lite.get("resultList", {}).get("result", []),
                  key=lambda x: (x.get("citedByCount", 0), x.get("isOpenAccess") == "Y"), reverse=True)
    if not rows:
        return []
    out = []
    for r in rows[:n]:
        # /article/MED/{pmid} trae MeSH y resumen; un OR de varios IDs en /search es mucho más lento
        x = get(f"https://www.ebi.ac.uk/europepmc/webservices/rest/article/MED/{r['id']}",
                params={"resultType": "core", "format": "json"}, timeout=120, retries=2).json().get("result") or {}
        if not x.get("pmid"):
            continue
        mesh = [m["descriptorName"] for m in (x.get("meshHeadingList") or {}).get("meshHeading", [])
                if m.get("majorTopic_YN") == "Y"][:3]
        ptypes = [t.lower() for t in (x.get("pubTypeList") or {}).get("pubType", [])]
        kind = ("Ensayo clínico" if any("randomized" in t for t in ptypes)
                else "Metaanálisis" if any("meta-analysis" in t for t in ptypes) else "Revisión sistemática")
        names = [a.strip() for a in (x.get("authorString") or "").rstrip(".").split(",") if a.strip()]
        out.append(paper(
            id="PMID:" + x["pmid"], source="Europe PMC", title=x.get("title", "").rstrip("."),
            authors=", ".join(names[:4]) + (", et al." if len(names) > 4 else ""),
            date=x.get("firstPublicationDate", ""),
            venue=((x.get("journalInfo") or {}).get("journal") or {}).get("title", "—"),
            url=f"https://europepmc.org/article/MED/{x['pmid']}", doi=x.get("doi", ""),
            label=kind, field="Medicine", topic=", ".join(mesh), tags=mesh,
            abstract=shorten(re.sub(r"<[^>]+>", " ", x.get("abstractText", ""))),
            citations=x.get("citedByCount", 0), oa=x.get("isOpenAccess") == "Y",
        ))
    out.sort(key=lambda p: (p["citations"], p["oa"]), reverse=True)
    log.info("EuropePMC medicas      %d resultados", len(out[:n]))
    return out[:n]


# ---------------------------------------------------------------- bioRxiv / medRxiv
def fetch_rxiv(server: str, since: date, until: date, n: int) -> dict[str, list[dict]]:
    """Preprints nuevos (v1) de bioRxiv/medRxiv, repartidos por área.

    La API no ofrece señal de relevancia: se toman los más recientes cuidando
    que no se repita la categoría, para dar variedad.
    """
    if n <= 0:
        return {}
    start = max(since, until - timedelta(days=3))  # la API pagina de a 100
    data = get(f"https://api.biorxiv.org/details/{server}/{start.isoformat()}/{until.isoformat()}/0").json()
    picked: dict[str, list[dict]] = {}
    seen_cats: set[str] = set()
    for x in sorted(data.get("collection", []), key=lambda r: r.get("date", ""), reverse=True):
        cat = (x.get("category") or "").strip().lower()
        if x.get("version") != "1" or cat in seen_cats:
            continue
        area = "medicas" if server == "medrxiv" or cat in C.BIORXIV_TO_MEDICAS else "naturales"
        bucket = picked.setdefault(area, [])
        if len(bucket) >= n:
            continue
        seen_cats.add(cat)
        names = [a.strip() for a in (x.get("authors") or "").split(";") if a.strip()]
        bucket.append(paper(
            id=f"{server}:{x['doi']}", source=server.replace("rxiv", "Rxiv"),
            title=x.get("title", ""), authors=", ".join(names[:4]) + (", et al." if len(names) > 4 else ""),
            date=x.get("date", ""), venue=server.replace("rxiv", "Rxiv"),
            url=f"https://www.{server}.org/content/{x['doi']}v1", doi=x["doi"], label="Preprint",
            topic=cat.capitalize(), abstract=shorten(x.get("abstract", "")), oa=True,
            pdf=f"https://www.{server}.org/content/{x['doi']}v1.full.pdf",
        ))
    log.info("%-8s %s", server, {k: len(v) for k, v in picked.items()})
    return picked


# ---------------------------------------------------------------- enriquecimiento por DOI
def _polite_get(url: str, **kw) -> requests.Response | None:
    time.sleep(C.POLITE_DELAY)
    try:
        r = SESSION.get(url, timeout=30, **kw)
        return r if r.ok else None
    except requests.RequestException as e:
        log.warning("%s falló: %s", url, e)
        return None


def enrich_unpaywall(papers: list[dict], cache: dict) -> None:
    """PDF de acceso abierto. OpenAlex ya trae best_oa_location (datos de Unpaywall);
    se consulta Unpaywall directo solo para los que siguen sin PDF."""
    store = cache.setdefault("unpaywall", {})
    if not C.CONTACT_EMAIL:
        log.info("Unpaywall omitido: define CONTACT_EMAIL")
    calls = 0
    for p in papers:
        if p["pdf"] or not p["doi"]:
            continue
        if p["doi"] not in store and C.CONTACT_EMAIL and calls < C.UNPAYWALL_MAX:
            calls += 1
            r = _polite_get(f"https://api.unpaywall.org/v2/{p['doi']}", params={"email": C.CONTACT_EMAIL})
            best = (r.json().get("best_oa_location") or {}) if r else {}
            store[p["doi"]] = best.get("url_for_pdf") or ""  # solo PDFs reales, no landing pages
        if store.get(p["doi"]):
            p["pdf"], p["oa"] = store[p["doi"]], True
    log.info("Unpaywall: %d consultas", calls)


def enrich_opencitations(papers: list[dict], cache: dict, today: str) -> None:
    """Citas abiertas (COCI). Se guarda por semana para no repetir consultas."""
    store = cache.setdefault("opencitations", {})
    headers = {"authorization": C.OPENCITATIONS_TOKEN} if C.OPENCITATIONS_TOKEN else {}
    calls = 0
    for p in sorted((p for p in papers if p["doi"]), key=lambda p: -p["citations"]):
        hit = store.get(p["doi"])
        if (not hit or hit["date"] != today) and calls < C.OPENCITATIONS_MAX:
            calls += 1
            r = _polite_get(f"https://api.opencitations.net/index/v2/citation-count/doi:{p['doi']}", headers=headers)
            if r:
                try:
                    store[p["doi"]] = {"n": int(r.json()[0]["count"]), "date": today}
                except (ValueError, KeyError, IndexError):
                    pass
        if p["doi"] in store:
            p["oc_citations"] = store[p["doi"]]["n"]
    log.info("OpenCitations: %d consultas", calls)


def enrich_crossref(papers: list[dict]) -> None:
    """Rellena autores, revista, fecha o resumen faltantes con los metadatos del DOI."""
    calls = 0
    params = {"mailto": C.CONTACT_EMAIL} if C.CONTACT_EMAIL else None
    for p in papers:
        missing = not p["authors"] or p["venue"] in ("", "—") or not p["abstract"] or not p["date"]
        if not (missing and p["doi"]) or calls >= C.CROSSREF_MAX:
            continue
        calls += 1
        r = _polite_get(f"https://api.crossref.org/works/{p['doi']}", params=params)
        if not r:
            continue
        m = r.json().get("message", {})
        if not p["authors"]:
            names = [f"{a.get('given', '')} {a.get('family', '')}".strip() for a in m.get("author", [])]
            p["authors"] = ", ".join(names[:4]) + (", et al." if len(names) > 4 else "")
        if p["venue"] in ("", "—") and m.get("container-title"):
            p["venue"] = m["container-title"][0]
        if not p["abstract"] and m.get("abstract"):
            p["abstract"] = shorten(re.sub(r"<[^>]+>", " ", m["abstract"]))
        if not p["date"]:
            parts = (m.get("published") or {}).get("date-parts", [[None]])[0]
            p["date"] = "-".join(f"{x:02d}" if i else str(x) for i, x in enumerate(parts) if x)
    log.info("Crossref: %d consultas", calls)


def score(p: dict) -> int:
    """Ranking: el máximo entre citas de OpenAlex y de OpenCitations (validación cruzada)."""
    return max(p["citations"] or 0, p["oc_citations"] or 0)


# ---------------------------------------------------------------- Semantic Scholar
def enrich_tldr(papers: list[dict], cache: dict) -> None:
    """TLDR vía endpoint batch (1-2 requests). Prioriza artículos con DOI."""
    pending = [p for p in papers if p["id"] not in cache["tldr"]]
    pending.sort(key=lambda p: (not p["doi"], -p["citations"]))
    pending = pending[: C.S2_MAX_PAPERS]
    ids, owners = [], []
    for p in pending:
        if p["doi"]:
            ids.append("DOI:" + p["doi"])
        elif p.get("arxiv_id"):
            ids.append("ARXIV:" + p["arxiv_id"])
        else:
            continue
        owners.append(p["id"])
    if ids:
        headers = {"x-api-key": C.S2_API_KEY} if C.S2_API_KEY else {}
        for attempt in range(5):  # el pool sin key devuelve 429 con frecuencia
            r = SESSION.post("https://api.semanticscholar.org/graph/v1/paper/batch",
                             params={"fields": "tldr"}, json={"ids": ids},
                             headers=headers, timeout=40)
            if r.status_code == 429:
                time.sleep(10 * (attempt + 1))
                continue
            break
        if r.ok:
            for pid, item in zip(owners, r.json()):
                txt = ((item or {}).get("tldr") or {}).get("text") or ""
                cache["tldr"][pid] = txt
        else:
            log.warning("Semantic Scholar respondió %s; se omite TLDR", r.status_code)
    for p in papers:
        p["tldr"] = cache["tldr"].get(p["id"], "")


# ---------------------------------------------------------------- render
def render(digest: dict) -> None:
    env = Environment(loader=FileSystemLoader("templates"), autoescape=select_autoescape(["html", "html.j2"]))
    tpl = env.get_template("digest.html.j2")
    out = Path(C.OUTPUT_DIR)
    (out / "archive").mkdir(parents=True, exist_ok=True)
    (out / "data").mkdir(parents=True, exist_ok=True)
    stamp = digest["week_end"]
    archive = sorted((p.stem for p in (out / "archive").glob("*.html")), reverse=True)
    if stamp not in archive:
        archive.insert(0, stamp)
    (out / "data" / f"{stamp}.json").write_text(json.dumps(digest, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "archive" / f"{stamp}.html").write_text(tpl.render(d=digest, archive=archive, root="../"), encoding="utf-8")
    (out / "index.html").write_text(tpl.render(d=digest, archive=archive, root=""), encoding="utf-8")
    md = env.get_template("digest.md.j2").render(d=digest)
    (out / "digest.md").write_text(md, encoding="utf-8")
    (out / "archive" / f"{stamp}.md").write_text(md, encoding="utf-8")
    (out / ".nojekyll").touch()
    log.info("Digest escrito en %s/", out)


def safe(fn, *args, default=None, what=""):
    """Una fuente caída no tumba el digest: se registra y se sigue."""
    try:
        return fn(*args)
    except (requests.RequestException, ET.ParseError, ValueError, KeyError) as e:
        log.error("%s falló: %s", what or fn.__name__, e)
        return default


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    until = date.today()
    since = until - timedelta(days=C.DAYS_BACK)
    cache = load_cache()

    # 1) Descubrimiento ----------------------------------------------------
    extra: dict[str, list[dict]] = {k: [] for k in C.AREAS}
    extra["medicas"] += safe(fetch_europepmc, since, until, C.PER_AREA_EUROPEPMC, default=[], what="Europe PMC")
    for server in ("biorxiv", "medrxiv"):
        for area, ps in (safe(fetch_rxiv, server, since, until, C.PER_SERVER_RXIV, default={}, what=server)).items():
            extra[area] += ps

    sections, all_papers, used_dois = [], [], set()

    def fresh(xs: list[dict], limit: int) -> list[dict]:
        """Descarta lo ya publicado (cache) y duplicados por DOI entre fuentes."""
        out = []
        for p in xs:
            if p["id"] in cache["seen"] or (p["doi"] and (p["doi"] in used_dois or p["doi"] in cache["seen"])):
                continue
            out.append(p)
            if p["doi"]:
                used_dois.add(p["doi"])
            if len(out) >= limit:
                break
        return out

    for key, area in C.AREAS.items():
        oa, oa_pre = safe(fetch_openalex, key, area, since, until, default=([], []), what=f"OpenAlex {key}")
        ax = safe(fetch_arxiv, key, area["arxiv"], since, C.PER_AREA_ARXIV, default=[], what=f"arXiv {key}")
        articles = fresh(oa, C.PER_AREA_OPENALEX)
        clinical = fresh([p for p in extra[key] if p["source"] == "Europe PMC"], C.PER_AREA_EUROPEPMC)
        preprints = (fresh(oa_pre, C.PER_AREA_PREPRINTS)
                     + fresh([p for p in extra[key] if p["source"] != "Europe PMC"], 2 * C.PER_SERVER_RXIV)
                     + fresh(ax, C.PER_AREA_ARXIV))
        sections.append({"key": key, "name": area["nombre"], "short": area["corto"],
                         "articles": articles + clinical, "preprints": preprints})
        all_papers += articles + clinical + preprints

    # 2) Enriquecimiento (todas con topes) --------------------------------
    enrich_crossref(all_papers)
    enrich_unpaywall(all_papers, cache)
    enrich_opencitations(all_papers, cache, until.isoformat())
    enrich_tldr(all_papers, cache)

    if not all_papers:
        log.error("Ninguna fuente devolvió trabajos nuevos: no se sobrescribe el sitio")
        return 1

    # 3) Ranking final y salida -------------------------------------------
    for s in sections:
        s["articles"].sort(key=score, reverse=True)
        s["papers"] = s["articles"] + s["preprints"]
    for p in all_papers:
        cache["seen"][p["id"]] = until.isoformat()
        if p["doi"]:
            cache["seen"][p["doi"]] = until.isoformat()
    digest = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "week_start": since.isoformat(), "week_end": until.isoformat(),
        "total": len(all_papers), "sections": sections,
        "sources": sorted({p["source"] for p in all_papers}),
    }
    render(digest)
    save_cache(cache)
    return 0


if __name__ == "__main__":
    sys.exit(main())
