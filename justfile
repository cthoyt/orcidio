format:
    uvx ruff format
    uvx ruff check --fix --unsafe-fixes
    uvx rumdl format

update-wikidata:
    uv run update_wikidata.py

build:
    uv run build.py
