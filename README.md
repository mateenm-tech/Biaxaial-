# Biaxaial-
All papers

## Design Thinking paper downloader

`download_design_thinking_papers.py` pulls open-access papers on Design Thinking
from OpenAlex, restricted by default to a curated whitelist of Scopus/Web-of-Science
grade design journals (`JOURNAL_WHITELIST` in the script). It only saves PDFs that
are legally open access (via OpenAlex/Unpaywall); paywalled matches are listed with
their DOI in the CSV so you can pull them through your library instead.

### Setup

```bash
pip install -r requirements.txt
```

### Run

```bash
python download_design_thinking_papers.py --email you@example.com
python download_design_thinking_papers.py --email you@example.com --max 300 --from-year 2010
python download_design_thinking_papers.py --email you@example.com --any-journal --min-citations 20
```

`--email` is required (OpenAlex/Unpaywall's polite-pool contact, not stored anywhere).

### Output

- `papers/` — downloaded PDFs (git-ignored, not committed — see below)
- `papers.csv` — metadata for every matching paper, including paywalled ones,
  and the `license` OpenAlex reports for the best OA copy of each

### Why the PDFs aren't committed to this repo

Two separate reasons, both worth knowing before overriding `.gitignore`:

1. **Legal**: `open_access.is_oa = true` means the paper is free to *read*, not
   necessarily free to *redistribute*. A lot of "open access" is bronze OA —
   free on the publisher's site with no license attached. Re-hosting those
   PDFs in a repo (especially a public one) isn't automatically covered by
   the fact that you downloaded them for free. Check the `license` column in
   `papers.csv` (e.g. `cc-by`) before treating a paper as safe to redistribute.
2. **Mechanical**: git is a poor fit for a growing folder of PDF binaries —
   every clone pulls the full history, and it only gets worse over time.

If you want the corpus tracked, use something built for large binary files
(git-lfs, cloud storage, a dedicated archive) rather than committing raw PDFs.

### `--any-journal` caveat

`--any-journal` drops the whitelist and accepts any journal indexed by Crossref
above a citation threshold. Crossref indexing is a very low bar — it covers
most journals with a DOI, reputable or not. Use the default whitelist if
"indexed" is meant to imply community-accepted, reputable venues; use
`--any-journal` only if you're deliberately casting a wider net and are
prepared to sanity-check the journal names in `papers.csv` yourself.

