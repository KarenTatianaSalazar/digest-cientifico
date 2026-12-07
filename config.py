"""Configuración del digest: mapeo OpenAlex fields -> 5 áreas OCDE FORD 2015."""
import os

# IDs de "fields" de OpenAlex (26 en total, taxonomía basada en ASJC/Scopus).
AREAS = {
    "naturales": {
        "corto": "Naturales",
        "nombre": "Ciencias naturales y exactas",
        # 11 Agric & Biol, 13 Bioquímica/Genética, 16 Química, 19 Tierra y planetas,
        # 23 Ambientales, 24 Inmunología y microbiología, 26 Matemáticas,
        # 31 Física y astronomía, 34 Veterinaria (agro/vet integrados aquí)
        "fields": [11, 13, 16, 19, 23, 24, 26, 31, 34],
        "arxiv": ["math", "physics", "astro-ph", "cond-mat", "quant-ph", "q-bio", "hep-th", "gr-qc", "nlin", "stat.ME"],
    },
    "ingenieria": {
        "corto": "Ingeniería",
        "nombre": "Ingeniería y tecnología",
        # 15 Ing. química, 17 Computación, 21 Energía, 22 Ingeniería, 25 Materiales
        "fields": [15, 17, 21, 22, 25],
        "arxiv": ["cs", "eess", "stat.ML"],
    },
    "medicas": {
        "corto": "Salud",
        "nombre": "Ciencias médicas y de la salud",
        # 27 Medicina, 28 Neurociencia, 29 Enfermería, 30 Farmacología,
        # 35 Odontología, 36 Profesiones de la salud
        "fields": [27, 28, 29, 30, 35, 36],
        "arxiv": [],  # arXiv casi no publica medicina clínica
    },
    "sociales": {
        "corto": "Sociales",
        "nombre": "Ciencias sociales",
        # 14 Negocios, 18 Ciencias de la decisión, 20 Economía, 32 Psicología,
        # 33 Ciencias sociales (incluye Educación, subfield 3304)
        "fields": [14, 18, 20, 32, 33],
        "arxiv": ["econ", "q-fin", "cs.CY", "physics.soc-ph"],
    },
    "humanidades": {
        "corto": "Humanidades",
        "nombre": "Humanidades y artes",
        "fields": [12],  # 12 Artes y humanidades
        "arxiv": [],
    },
}

# Subfields a excluir, si se quiere (p. ej. 3304 = Education). Vacío: Educación
# queda incluida en Ciencias sociales, como en OCDE FORD (5.3).
EXCLUDED_SUBFIELDS: list[int] = []

DAYS_BACK = int(os.getenv("DIGEST_DAYS_BACK", "7"))
PER_AREA_OPENALEX = int(os.getenv("DIGEST_PER_AREA", "8"))
PER_AREA_ARXIV = int(os.getenv("DIGEST_PER_AREA_ARXIV", "3"))
S2_MAX_PAPERS = int(os.getenv("DIGEST_S2_MAX", "20"))   # tope de enriquecimiento TLDR
LANGUAGES = ["en", "es"]

# Calidad: solo fuentes "core" de OpenAlex (lista curada CWTS). Filtra revistas
# depredadoras y metadatos basura. Los preprints se consultan aparte.
ONLY_CORE_SOURCES = os.getenv("DIGEST_ONLY_CORE", "1") == "1"
PER_AREA_PREPRINTS = int(os.getenv("DIGEST_PER_AREA_PREPRINTS", "2"))
# Servidores de preprints / working papers aceptados en la consulta de preprints
PREPRINT_SERVERS = r"ssrn|medrxiv|biorxiv|psyarxiv|socarxiv|research square|preprints\.org|repec|nber|osf preprints|chemrxiv|techrxiv|eartharxiv|edarxiv"

# OpenAlex: la API key gratuita (cuenta free = $1/día) es opcional; sin key alcanza
# para ~10 requests/semana de este proyecto. Se pasa como secret OPENALEX_API_KEY.
OPENALEX_API_KEY = os.getenv("OPENALEX_API_KEY", "")
S2_API_KEY = os.getenv("S2_API_KEY", "")  # opcional, gratis bajo solicitud
USER_AGENT = "sci-digest/1.0 (+https://github.com/; open-source weekly digest)"

CACHE_FILE = "data/cache.json"
OUTPUT_DIR = "docs"

# ------------------------------------------------------------ fuentes adicionales
# Europe PMC (incluye todo PubMed/MEDLINE, SRC:MED). Se buscan ensayos clínicos y
# metaanálisis de la semana: el tipo de estudio de mayor valor para Salud.
EUROPEPMC_PUB_TYPES = ["randomized controlled trial", "meta-analysis", "systematic review"]
PER_AREA_EUROPEPMC = int(os.getenv("DIGEST_PER_EUROPEPMC", "3"))

# bioRxiv / medRxiv: preprints nuevos (versión 1) de los últimos días.
# medRxiv -> Salud; bioRxiv -> Naturales, salvo las categorías listadas abajo.
PER_SERVER_RXIV = int(os.getenv("DIGEST_PER_RXIV", "2"))
BIORXIV_TO_MEDICAS = {"neuroscience", "pharmacology and toxicology", "immunology"}

# Email de contacto: Unpaywall lo exige y Crossref/OpenCitations lo agradecen
# (pool "polite"). Usa un buzón del proyecto, no uno personal.
CONTACT_EMAIL = os.getenv("CONTACT_EMAIL", "")
UNPAYWALL_MAX = int(os.getenv("DIGEST_UNPAYWALL_MAX", "60"))       # llamadas / ejecución
OPENCITATIONS_MAX = int(os.getenv("DIGEST_OPENCITATIONS_MAX", "40"))
OPENCITATIONS_TOKEN = os.getenv("OPENCITATIONS_TOKEN", "")           # opcional, gratis
CROSSREF_MAX = int(os.getenv("DIGEST_CROSSREF_MAX", "20"))
POLITE_DELAY = float(os.getenv("DIGEST_POLITE_DELAY", "0.25"))       # s entre llamadas
