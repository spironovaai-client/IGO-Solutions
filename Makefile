PY ?= .venv/bin/python
BASE ?= http://127.0.0.1:8000

.PHONY: dev init-db create-admin test test-pg e2e audit inventory screenshots perf vendor lottie og

dev:
	$(PY) -m uvicorn app.main:app --reload --reload-dir app

init-db:
	$(PY) -m app.cli init-db

create-admin:
	@read -p "Email: " email; read -p "Full name: " name; \
	$(PY) -m app.cli create-user --email "$$email" --name "$$name" --role admin

test:
	$(PY) -m pytest

# Same suite against PostgreSQL (tables in that database are dropped and recreated):
#   make test-pg TEST_DATABASE_URL=postgresql://user@localhost:5432/igo_test
test-pg:
	TEST_DATABASE_URL=$(TEST_DATABASE_URL) $(PY) -m pytest

e2e:
	$(PY) -m pytest -m e2e tests/e2e

audit:
	$(PY) -m pip_audit -r requirements.txt
	$(PY) scripts/fetch_vendor.py --verify

inventory:
	$(PY) content/migration/build_inventory.py

screenshots:
	$(PY) scripts/visual_check.py --base $(BASE) --out var/screenshots \
	  --paths / /about /services /products /products/i-know /contact /careers /news --widths 375 768 1024 1440

perf:
	$(PY) scripts/perf_check.py --base $(BASE) --paths / /about /products/i-know /contact

vendor:
	$(PY) scripts/fetch_vendor.py

lottie:
	$(PY) scripts/build_lottie.py

og:
	$(PY) scripts/generate_og_image.py
