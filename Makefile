CONDA ?= $(shell command -v conda || echo $(HOME)/miniconda3/bin/conda)
ENV := distress-ew
PY := $(CONDA) run --no-capture-output -n $(ENV) python

.PHONY: setup data download stage eda panel test lint

setup:
	$(CONDA) env create -f environment.yml -y || $(CONDA) env update -f environment.yml --prune

data: download stage

download:
	$(PY) -m src.ingest.download

stage:
	$(PY) -m src.ingest.stage

eda:
	$(PY) -m src.eda.fetch_text
	$(PY) -m jupyter nbconvert --to notebook --execute --inplace \
		--ExecutePreprocessor.timeout=900 notebooks/0*.ipynb
	$(PY) -m jupyter nbconvert --to html --output-dir reports/eda notebooks/0*.ipynb

panel:
	$(PY) -m src.panel.run build
	$(PY) -m src.panel.artefact_check

test:
	$(PY) -m pytest -q

lint:
	$(PY) -m ruff check src tests
