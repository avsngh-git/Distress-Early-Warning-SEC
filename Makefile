CONDA ?= $(shell command -v conda || echo $(HOME)/miniconda3/bin/conda)
ENV := distress-ew
PY := $(CONDA) run --no-capture-output -n $(ENV) python

.PHONY: setup data download stage eda panel labels test lint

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
	$(PY) -m src.panel.run build --exclude tag:labels+
	$(PY) -m src.panel.artefact_check

# Label texts are downloaded once (python -m src.labels.fetch, resumable, about 2 hours).
# This rebuilds the tables from the texts and the readings in labels/, then the dbt models.
labels:
	$(PY) -m src.labels.prepare form25 item401 going_concern item204
	$(PY) -m src.panel.run build --select tag:labels+

test:
	$(PY) -m pytest -q

lint:
	$(PY) -m ruff check src tests
