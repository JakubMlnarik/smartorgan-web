# smartorgan.cz — static site generator

A minimal Python script that eliminates HTML redundancy (header, footer, menu, boilerplate) across the site's pages (9 pages × 6 languages).

## Prerequisites

- Python 3
- [Pillow](https://python-pillow.org/) (for automatic thumbnail generation)

### Setup (recommended: virtual environment)

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install Pillow
```

## Usage

```sh
python3 build.py
```

## Local testing
```sh
cd smartorgan-web
python3 -m http.server 8000
```

This regenerates all `.html` / `.htm` files in the project root and automatically generates thumbnail images (`-thumb.jpg`) for every gallery image that references one.

## File structure

| Path | Purpose |
|---|---|
| `build.py` | Generator script with templates + page metadata |
| `content/` | Page-specific content — just the `<div class="text">` interior |
| `index.html`, `{cs,en,de,nl,it,pl}/*.html` | **Generated** output (55 files) |
| `styles.css` | Stylesheet (not generated) |

## Workflow

1. Edit content in `content/<filename>`.
2. Edit page metadata (title, h1, keywords, etc.) in the `PAGES` list inside `build.py` if needed.
3. Run `python3 build.py`.
4. Commit both `content/` and the generated HTML files.

## Regenerated files

Each language has its own folder. The root `index.html` is a copy of the Czech homepage; `cs/index.html` is a redirect stub to `/` so the Czech homepage has a single canonical URL.

### Czech (`cs/`)
- `cs/index.html` (also copied to root `index.html`)
- `cs/cecilia.html`
- `cs/organ.html`
- `cs/services.html`
- `cs/contact.html`
- `cs/keyboards.html`
- `cs/midi-modules.html`
- `cs/tabula-magna.html`
- `cs/about.html`

### English (`en/`)
- `en/index.html`
- `en/cecilia.html`
- `en/organ.html`
- `en/services.html`
- `en/contact.html`
- `en/keyboards.html`
- `en/midi-modules.html`
- `en/tabula-magna.html`
- `en/about.html`

### German (`de/`)
- `de/index.html`
- `de/cecilia.html`
- `de/organ.html`
- `de/services.html`
- `de/contact.html`
- `de/keyboards.html`
- `de/midi-modules.html`
- `de/tabula-magna.html`
- `de/about.html`

### Dutch (`nl/`)
- `nl/index.html`
- `nl/cecilia.html`
- `nl/organ.html`
- `nl/services.html`
- `nl/contact.html`
- `nl/keyboards.html`
- `nl/midi-modules.html`
- `nl/tabula-magna.html`
- `nl/about.html`

### Italian (`it/`)
- `it/index.html`
- `it/cecilia.html`
- `it/organ.html`
- `it/services.html`
- `it/contact.html`
- `it/keyboards.html`
- `it/midi-modules.html`
- `it/tabula-magna.html`
- `it/about.html`

### Polish (`pl/`)
- `pl/index.html`
- `pl/cecilia.html`
- `pl/organ.html`
- `pl/services.html`
- `pl/contact.html`
- `pl/keyboards.html`
- `pl/midi-modules.html`
- `pl/tabula-magna.html`
- `pl/about.html`
