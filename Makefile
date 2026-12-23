CONDA ?= $(shell command -v conda || echo $(HOME)/miniconda3/bin/conda)
ENV := distress-ew
PY := $(CONDA) run --no-capture-output -n $(ENV) python

.PHONY: setup data download stage eda panel labels models tune errors features prices price-test unpriced financing small-list wording market last-inputs survival policy shock test lint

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
	$(PY) -m src.labels.prepare form25 item401 going_concern bankruptcy item204
	$(PY) -m src.panel.run build --select tag:labels+

# Rolling tests only: the vault (scoring dates from models.vault_start) is never read.
models:
	$(PY) -m src.models.run

# Exploratory: tuned against fixed XGBoost, after make models (about 75 minutes on a GPU).
tune:
	$(PY) -m src.models.tune

# Survival curves by risk band, after make models.
survival:
	$(PY) -m src.models.survival

# Review policy: break-even cost, other capacities, reasons for each name. After `models`.
# It also reads the scores stored when the vault was opened; it scores nothing there.
policy:
	$(PY) -m src.policy.run
	$(PY) -m src.policy.rest

# BF Borgers clients after the ban, against similar companies. Needs `models` and the final test.
shock:
	$(PY) -m src.shock.run

# Exploratory: does the market value of the shares help the main model? Needs `prices`.
market:
	$(PY) -m src.models.market

# Exploratory: do going-concern doubt in 10-Qs and 8-K news help? Downloads 48,000 files (hours).
last-inputs:
	$(PY) -m src.models.quarterly_fetch
	$(PY) -m src.models.last_inputs read
	$(PY) -m src.models.last_inputs

# Exploratory: why the deployed model misses events, after make tune.
errors:
	$(PY) -m src.models.errors

# Exploratory: do engineered inputs help gradient boosting?
features:
	$(PY) -m src.models.features

# Share prices from the SEC fails-to-deliver files. Run before `models`.
prices:
	$(PY) -m src.prices.fetch
	$(PY) -m src.prices.match

# Do share prices help gradient boosting? Needs `prices` and `models`.
price-test:
	$(PY) -m src.models.prices

# Exploratory: companies without a price, and similar-sized companies. Needs `prices`.
unpriced:
	$(PY) -m src.models.unpriced

# Exploratory: borrowing and share-sale signals for very small companies. Needs `prices`.
financing:
	$(PY) -m src.models.financing

# Exploratory: a separate review list for very small companies. Needs `models`.
small-list:
	$(PY) -m src.models.small_list

# Does the wording of the 10-K help? A sample test. Needs `price-test`.
wording:
	$(PY) -m src.models.wording

test:
	$(PY) -m pytest -q

lint:
	$(PY) -m ruff check src tests
