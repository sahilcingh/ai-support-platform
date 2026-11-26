# On Windows use tasks.ps1 instead: .\tasks.ps1 <target>
PY ?= .venv/bin/python

.PHONY: venv up down seed simulate lag index ask run eval test

venv:
	python3.12 -m venv .venv && $(PY) -m pip install -r requirements.txt

up:
	docker compose up -d --wait

down:
	docker compose down

seed:
	$(PY) -m scripts.seed_topics

simulate:
	$(PY) -m simulator.run_all

lag:
	$(PY) -m scripts.watch_lag

index:
	$(PY) -m app.rag

# make ask Q="Which consumer groups are lagging?"
ask:
	$(PY) -m app.graph "$(Q)"

# API on :8000 and Streamlit UI on :8501
run:
	$(PY) -m scripts.run_app

eval:
	$(PY) -m eval.run_eval

test:
	$(PY) -m pytest -q
