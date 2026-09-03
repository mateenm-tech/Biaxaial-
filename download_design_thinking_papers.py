#!/usr/bin/env python3
"""
Download open-access papers on Design Thinking from reputable, indexed journals.

Sources (free and legal):
  - OpenAlex   : search, metadata, journal filtering   https://openalex.org
  - Unpaywall  : fallback lookup for legal open-access PDF links

Install:
  pip install -r requirements.txt

Run:
  python download_design_thinking_papers.py --email you@example.com
  python download_design_thinking_papers.py --email you@example.com --max 300 --from-year 2010
  python download_design_thinking_papers.py --email you@example.com --any-journal --min-citations 20

Output:
  papers/                 downloaded open-access PDFs
  papers.csv              metadata for ALL matching papers (incl. paywalled ones with DOI)

Only open-access PDFs are saved. Paywalled papers are listed in papers.csv so you
can retrieve them through your university library.

Note on licensing: `open_access.is_oa = true` only means the PDF is free to READ.
Many "OA" papers (especially "bronze" OA) carry no license granting redistribution
rights, so downloading one does not automatically make it yours to re-share or
store in a public repo. The CSV includes the `license` OpenAlex reports for each
best-OA location (e.g. cc-by, cc-by-nc, or blank/unknown) so you can make that
call per paper instead of assuming OA == free-to-redistribute.
"""

import argparse
import csv
import os
import re
import sys
import time

import requests

OPENALEX_WORKS = "https://api.openalex.org/works"
OPENALEX_SOURCES = "https://api.openalex.org/sources"
UNPAYWALL = "https://api.unpaywall.org/v2/"

CSV_FIELDS = [
    "year", "title", "authors", "journal", "doi", "cited_by",
    "open_access", "license", "pdf_path", "openalex_id",
]

# Well-regarded journals (Scopus / Web of Science indexed) that regularly
# publish design-thinking research. Edit freely.
JOURNAL_WHITELIST = [
    "Design Studies",
    "Design Issues",
    "International Journal of Design",
    "The Design Journal",
    "She Ji: The Journal of Design, Economics, and Innovation",
    "CoDesign",
    "Design Science",
    "Journal of Engineering Design",
    "Research in Engineering Design",
    "Journal of Product Innovation Management",
    "Creativity and Innovation Management",
    "International Journal of Technology and Design Education",
    "Journal of Design Research",
    "Thinking Skills and Creativity",
    "Technovation",
    "Journal of Business Research",
    "California Management Review",
    "MIS Quarterly",
    "Journal of Strategic Information Systems",
]


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def get(url, params=None, headers=None, retries=3, timeout=30):
    for attempt in range(retries):
        try:
            r = requests.get(url, params=params, headers=headers, timeout=timeout)
            if r.status_code == 429:
                time.sleep(5 * (attempt + 1))
                continue
            r.raise_for_status()
            return r
        except requests.RequestException as e:
            if attempt == retries - 1:
                print(f"  ! request failed: {e}", file=sys.stderr)
                return None
            time.sleep(2 * (attempt + 1))
    return None


def get_json(url, params=None, headers=None, retries=3, timeout=30):
    """get() + safe JSON decode. Returns None on any transport or parse failure."""
    r = get(url, params=params, headers=headers, retries=retries, timeout=timeout)
    if r is None:
        return None
    try:
        return r.json()
    except ValueError:
        print(f"  ! non-JSON response from {url}", file=sys.stderr)
        return None


def slugify(text, max_len=60):
    text = re.sub(r"[^\w\s-]", "", text or "").strip().lower()
    text = re.sub(r"[\s_]+", "-", text)
    return text[:max_len].rstrip("-") or "untitled"


def resolve_journal_ids(names, email):
    """Map journal names to OpenAlex source IDs."""
    ids = {}
    for name in names:
        data = get_json(OPENALEX_SOURCES, params={"search": name, "per-page": 5, "mailto": email})
        if not data:
            print(f"  ! could not query OpenAlex for journal: {name}")
            continue
        results = data.get("results", [])
        for src in results:
            if src.get("type") == "journal" and src["display_name"].lower() == name.lower():
                ids[name] = src["id"].rsplit("/", 1)[-1]
                break
        else:
            # fall back to first journal hit
            for src in results:
                if src.get("type") == "journal":
                    ids[name] = src["id"].rsplit("/", 1)[-1]
                    print(f"  ~ '{name}' matched loosely to '{src['display_name']}'")
                    break
        if name not in ids:
            print(f"  ! journal not found on OpenAlex: {name}")
        time.sleep(0.2)
    return ids


def search_works(query, email, journal_ids, from_year, any_journal, min_citations, max_results):
    filters = [
        f"title_and_abstract.search:{query}",
        "type:article",
        f"from_publication_date:{from_year}-01-01",
    ]
    if any_journal:
        filters.append("primary_location.source.type:journal")
        filters.append("indexed_in:crossref")
        filters.append(f"cited_by_count:>{min_citations - 1}")
    else:
        filters.append("primary_location.source.id:" + "|".join(journal_ids))

    params = {
        "filter": ",".join(filters),
        "select": "id,doi,title,publication_year,authorships,primary_location,"
                  "best_oa_location,open_access,cited_by_count",
        "per-page": 200,
        "cursor": "*",
        "sort": "cited_by_count:desc",
        "mailto": email,
    }

    results = []
    while len(results) < max_results:
        data = get_json(OPENALEX_WORKS, params=params)
        if not data:
            break
        results.extend(data.get("results", []))
        cursor = data.get("meta", {}).get("next_cursor")
        if not cursor:
            break
        params["cursor"] = cursor
        time.sleep(0.2)
    return results[:max_results]


def find_pdf_url(work, email):
    loc = work.get("best_oa_location") or {}
    if loc.get("pdf_url"):
        return loc["pdf_url"]
    doi = work.get("doi")
    if not doi or not work.get("open_access", {}).get("is_oa"):
        return None
    doi = doi.replace("https://doi.org/", "")
    data = get_json(UNPAYWALL + doi, params={"email": email})
    if not data:
        return None
    best = data.get("best_oa_location") or {}
    return best.get("url_for_pdf")


def download_pdf(url, path):
    headers = {"User-Agent": "Mozilla/5.0 (academic-research-script)"}
    r = get(url, headers=headers, timeout=60)
    if not r:
        return False
    if not r.content.startswith(b"%PDF"):
        return False  # got an HTML landing page, not a PDF
    with open(path, "wb") as f:
        f.write(r.content)
    return True


def write_csv(rows, csv_path):
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        writer.writeheader()
        writer.writerows(rows)


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def main():
    ap = argparse.ArgumentParser(description="Download OA Design Thinking papers.")
    ap.add_argument("--email", required=True, help="Your email (required by OpenAlex/Unpaywall)")
    ap.add_argument("--query", default="design thinking")
    ap.add_argument("--from-year", type=int, default=2000)
    ap.add_argument("--max", type=int, default=200, help="Max papers to process")
    ap.add_argument("--out", default="papers")
    ap.add_argument("--csv", default="papers.csv", help="Where to write the metadata CSV")
    ap.add_argument("--any-journal", action="store_true",
                    help="Ignore whitelist; use any Crossref-indexed journal + citation threshold. "
                         "Weaker quality bar than the whitelist -- Crossref indexes almost anything "
                         "with a DOI, so this can let low-quality venues through.")
    ap.add_argument("--min-citations", type=int, default=10,
                    help="Only used with --any-journal")
    ap.add_argument("--metadata-only", action="store_true", help="Skip PDF downloads")
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)

    journal_ids = []
    if not args.any_journal:
        print("Resolving journal IDs on OpenAlex...")
        ids = resolve_journal_ids(JOURNAL_WHITELIST, args.email)
        journal_ids = list(ids.values())
        if not journal_ids:
            sys.exit("No journals resolved. Check the whitelist or use --any-journal.")

    print(f"Searching OpenAlex for '{args.query}'...")
    works = search_works(args.query, args.email, journal_ids, args.from_year,
                         args.any_journal, args.min_citations, args.max)
    print(f"Found {len(works)} papers.\n")

    rows, downloaded = [], 0
    try:
        for i, w in enumerate(works, 1):
            title = w.get("title") or "Untitled"
            year = w.get("publication_year") or "n.d."
            journal = ((w.get("primary_location") or {}).get("source") or {}).get("display_name", "")
            authors = [a["author"]["display_name"] for a in w.get("authorships", []) if a.get("author")]
            first_last = slugify(authors[0].split()[-1], 20) if authors else "unknown"
            doi = w.get("doi") or ""
            is_oa = bool(w.get("open_access", {}).get("is_oa"))
            license_ = (w.get("best_oa_location") or {}).get("license") or ""
            pdf_path = ""

            print(f"[{i}/{len(works)}] {year} | {journal[:35]:35} | {title[:70]}")

            if is_oa and not args.metadata_only:
                url = find_pdf_url(w, args.email)
                if url:
                    fname = f"{year}_{first_last}_{slugify(title)}.pdf"
                    path = os.path.join(args.out, fname)
                    if os.path.exists(path) or download_pdf(url, path):
                        pdf_path = path
                        downloaded += 1
                        print("      -> saved")
                    else:
                        print("      -> OA link found but PDF fetch failed")
                else:
                    print("      -> OA but no direct PDF link")
                time.sleep(0.5)

            rows.append({
                "year": year,
                "title": title,
                "authors": "; ".join(authors),
                "journal": journal,
                "doi": doi,
                "cited_by": w.get("cited_by_count", 0),
                "open_access": is_oa,
                "license": license_,
                "pdf_path": pdf_path,
                "openalex_id": w.get("id", ""),
            })
    finally:
        # Always flush what we have, even on Ctrl-C or a mid-run crash --
        # a long run losing all its progress is worse than a truncated CSV.
        write_csv(rows, args.csv)

    paywalled = sum(1 for r in rows if not r["open_access"])
    print(f"\nDone. {downloaded} PDFs saved to '{args.out}/'.")
    print(f"{paywalled} papers are paywalled — DOIs are in {args.csv}; use your library access.")


if __name__ == "__main__":
    main()
