# Digest científico semanal

Sitio: `https://karentatianasalazar.github.io/digest-cientifico/` · Última edición en Markdown: [docs/digest.md](docs/digest.md)

Un pipeline en Python que cada lunes reúne los artículos científicos más destacados de la semana, los organiza en cinco áreas y los publica como un sitio estático. Es open source y no usa ningún servicio de pago.

## Aviso

Nada de este contenido me pertenece. Los artículos, resúmenes y metadatos son de sus autores y editoriales, y de los servicios que los publican. El sitio solo enlaza a las fuentes originales, no aloja PDFs y no tiene fines comerciales. Si eres autor o editor y quieres que retire una referencia, abre un issue.

## Por qué existe

Para estar al día seguía a mano varias revistas y repositorios, entrando página por página. No había un feed único que reuniera lo publicado en la semana, separara preprints de artículos revisados y guardara un historial sin trabajo manual. Este proyecto resuelve eso como un pequeño ETL semanal: extrae de APIs abiertas, normaliza y deduplica, y publica el resultado en GitHub Pages.

## Áreas

Basadas en la clasificación OCDE FORD 2015, a partir de los *fields* de OpenAlex:

- Ciencias naturales y exactas (incluye agrícolas y veterinarias)
- Ingeniería y tecnología
- Ciencias médicas y de la salud
- Ciencias sociales (incluye educación, psicología y economía)
- Humanidades y artes

El mapeo exacto está en `config.py`.

## Fuentes

Todas son gratuitas y se consultan por API, sin scraping.

- Descubrimiento: OpenAlex, arXiv, Europe PMC (incluye PubMed) y bioRxiv/medRxiv.
- Enriquecimiento: Semantic Scholar (resumen TL;DR), Unpaywall (PDF abierto), OpenCitations (citas abiertas) y Crossref (metadatos faltantes).

Cada fuente tiene un tope de consultas por ejecución, una pausa entre llamadas y caché en `data/cache.json`. Si una falla, el digest sigue con las demás.

## Cómo funciona

1. Busca los trabajos de los últimos 7 días en cada área.
2. Descarta duplicados entre fuentes y lo ya publicado en semanas anteriores.
3. Agrega PDF abierto, citas y TL;DR cuando existen.
4. Ordena por citas y separa los preprints en un bloque aparte.
5. Genera `docs/index.html`, `docs/digest.md` y una copia en `docs/archive/`.

## Publicarlo

1. Sube esta carpeta a un repositorio público.
2. En Settings → Pages, publica desde la rama `main`, carpeta `/docs`.
3. En Settings → Actions → General, activa "Read and write permissions".
4. En Settings → Secrets and variables → Actions, crea `CONTACT_EMAIL` con un correo del proyecto (Unpaywall lo exige). `OPENALEX_API_KEY`, `S2_API_KEY` y `OPENCITATIONS_TOKEN` son opcionales.
5. En Actions → Weekly digest → Run workflow, genera la primera edición. Después corre solo cada lunes.

Para correrlo en local:

```bash
pip install -r requirements.txt
python generate_digest.py
```

Los topes y opciones se ajustan con variables de entorno, documentadas en `config.py`.

## Limitaciones

- No hay una métrica abierta de "lo más leído". Se ordena por citas tempranas, que favorecen trabajos que ya circulaban como preprint.
- La clasificación por área la asigna OpenAlex de forma automática y a veces no coincide con el criterio humano.
- El TL;DR no existe para todos los trabajos, y OpenCitations tarda en registrar citas nuevas.
- Solo se incluyen trabajos en inglés y español, indexados en estas fuentes. El filtro de revistas *core* mejora la calidad, pero deja fuera algunas revistas legítimas.
- Los preprints no tienen revisión por pares; van etiquetados y separados.
- Depende de cuotas gratuitas: si una API limita o cae, esa fuente se omite esa semana.

## Créditos

Idea y decisiones del proyecto: Karen Salazar. Construido con ayuda de [Claude](https://claude.ai) (Anthropic), que colaboró en el diseño, el código y la documentación. Gracias a OpenAlex, arXiv, Europe PMC, bioRxiv/medRxiv, Semantic Scholar, Unpaywall, OpenCitations y Crossref por sus datos abiertos.

## Licencia

El código es MIT. El contenido enlazado conserva los derechos de sus autores y editoriales.
