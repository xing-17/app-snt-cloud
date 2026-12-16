# Makefile for app-snt-cloud (AWS resource management)

.PHONY: env install upgrade clean test lint bootstrap deploy preview refresh destroy outputs

# ==== App info ====
APP_NAME := $(shell grep '^name' pyproject.toml | head -1 | cut -d '"' -f2)
APP_ALIAS := 顺天
APP_VERS := $(shell grep '^version' pyproject.toml | head -1 | cut -d '"' -f2)
APP_PATH := $(abspath .)
TAG := [$(APP_NAME)@$(APP_ALIAS)]

# ==== Stack coordinates ====
# Stack of a module: make deploy P=snt A=prod M=storage
# P, A, M are the codes in platform.yml, account.yml and module.yml;
# modules/*/makefile uses the same names.
# Resolution of the codes and the Pulumi call itself live in engine/pulumi
P ?=
A ?=
M ?=

# UPSTREAM=1 / DOWNSTREAM=1 also run on the modules M depends on / that depend on M
# (deploy, destroy, preview, refresh)
UPSTREAM ?=
DOWNSTREAM ?=

PULUMI = uv run python -m engine.pulumi -P "$(P)" -A "$(A)" -M "$(M)"
SCOPE = $(if $(UPSTREAM),--upstream) $(if $(DOWNSTREAM),--downstream)

# ==== Python environment ====
PIP_SEED = @uv pip install --python .venv/bin/python pip

env:
	@echo "$(TAG) syncing .venv (pyproject.toml + uv.lock) ..."
	@command -v uv >/dev/null 2>&1 || curl -LsSf https://astral.sh/uv/install.sh | sh
	@uv sync
	$(PIP_SEED)
	@echo "$(TAG) env setup OK ✅"
	@echo "$(TAG) run with 'uv run <cmd>' or activate by 'source .venv/bin/activate'"

install:
	@echo "$(TAG) installing (uv.lock) ..."
	@uv sync --frozen
	$(PIP_SEED)
	@echo "$(TAG) 'dependencies' installed ✅"

upgrade:
	@echo "$(TAG) upgrading (pyproject.toml) ..."
	@uv lock --upgrade
	@uv sync
	$(PIP_SEED)
	@echo "$(TAG) 'dependencies' upgraded ✅"

# ==== Quality & cleanup ====
clean:
	@rm -rf build dist *.egg-info
	@find . -path ./.venv -prune -o -type d \( -name "__pycache__" -o -name ".pytest_cache" -o -name ".ruff_cache" -o -name ".mypy_cache" -o -name ".benchmarks" \) -prune -exec rm -rf {} +
	@find . -path ./.venv -prune -o -type f \( -name ".DS_Store" -o -name "*.pyc" -o -name "*.pyo" \) -delete
	@echo "$(TAG) build artifacts and caches cleaned ✅"

# T narrows the test run to a path: make test T=platforms/snt-cloud/modules/storage
T ?=
test:
	@uv run pytest $(T)

lint:
	@uv run ruff format .
	@uv run ruff check . --fix
	@uv run ruff check .
	@echo "$(TAG) lint checked ✅"

# ==== Pulumi ====
# Account level, once per account before first deploy: make bootstrap P=snt A=prod
# Credentials come from the AWS chain, e.g. AWS_PROFILE=<profile>
bootstrap:
	@echo "$(TAG) bootstrap $(P)-$(A)"
	@url=$$(uv run python -m engine.bootstrap -P "$(P)" -A "$(A)") && pulumi login "$$url"

deploy:
	@$(PULUMI) $(SCOPE) up

preview refresh destroy:
	@$(PULUMI) $(SCOPE) $@

# SECRETS=1 prints secret outputs in plain text: make outputs P=snt A=prod M=storage SECRETS=1
SECRETS ?=
outputs:
	@$(PULUMI) stack output $(if $(SECRETS),--show-secrets)
