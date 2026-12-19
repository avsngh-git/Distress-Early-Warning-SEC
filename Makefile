PY := .venv/bin/python

.PHONY: setup data download stage eda test lint

setup:
	python3 -m venv .venv
	.venv/bin/pip install -q -r requirements.txt

data: download stage

download:
	$(PY) -m src.ingest.download

stage:
	$(PY) -m src.ingest.stage

eda:
	$(PY) -m src.eda.fetch_text
	.venv/bin/jupyter nbconvert --to notebook --execute --inplace \
		--ExecutePreprocessor.timeout=900 notebooks/0*.ipynb
	.venv/bin/jupyter nbconvert --to html --output-dir reports/eda notebooks/0*.ipynb

test:
	$(PY) -m pytest -q

lint:
	$(PY) -m ruff check src tests
