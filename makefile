.PHONY: env install upgrade clean lint test deploy preview refresh destroy outputs

# Makefile for app-snt-cloud (AWS resource management)
APP_NAME := $(shell grep '^name' pyproject.toml | head -1 | cut -d '"' -f2)
APP_ALIAS := 顺天
APP_VERS := $(shell grep '^version' pyproject.toml | head -1 | cut -d '"' -f2)
APP_PATH := $(abspath .)

# Stack of a module: make deploy P=snt A=prod M=storage
# P, A, M are the codes in platform.yml, account.yml and module.yml; modules/*/makefile uses the same names.
# Stack name follows StackCoord: <platform>-<account>-<module>-stack
P ?=
A ?=
M ?=

CODE_SED := s/^  code: *"\{0,1\}\([^" ]*\).*/\1/p

# $(call find_dir,<parent dir>,<yml file name>,<code>): dir under <parent dir> whose yml has this code
define find_dir
$(if $(3),$(shell for f in $(1)/*/$(2); do [ -f "$$f" ] && [ "$$(sed -n '$(CODE_SED)' "$$f" | head -1)" = "$(3)" ] && { dirname "$$f"; break; }; done))
endef

PLATFORM_DIR = $(call find_dir,platforms,platform.yml,$(P))
ACCOUNT_DIR = $(call find_dir,$(PLATFORM_DIR)/accounts,account.yml,$(A))
MODULE_DIR = $(call find_dir,$(PLATFORM_DIR)/modules,module.yml,$(M))
STACK = $(P)-$(A)-$(M)-stack
PULUMI = pulumi --cwd $(MODULE_DIR) --stack $(STACK)

# Empty passphrase: the stacks hold no secret config
export PULUMI_CONFIG_PASSPHRASE ?=

env:
	@echo "[$(APP_NAME)@$(APP_ALIAS)] syncing .venv (pyproject.toml + uv.lock) ..."
	@command -v uv >/dev/null 2>&1 || curl -LsSf https://astral.sh/uv/install.sh | sh
	@uv sync
	@echo "[$(APP_NAME)@$(APP_ALIAS)] env setup OK ✅ "
	@echo "[$(APP_NAME)@$(APP_ALIAS)] run with 'uv run <cmd>' or activate by 'source .venv/bin/activate'"

install:
	@echo "[$(APP_NAME)@$(APP_ALIAS)] installing (uv.lock) ..."
	@uv sync --frozen
	@echo "[$(APP_NAME)@$(APP_ALIAS)] 'dependencies' installed ✅ "

upgrade:
	@echo "[$(APP_NAME)@$(APP_ALIAS)] upgrading (pyproject.toml) ..."
	@uv lock --upgrade
	@uv sync
	@echo "[$(APP_NAME)@$(APP_ALIAS)] 'dependencies' upgraded ✅ "

clean:
	@rm -rf build dist *.egg-info
	@echo "[$(APP_NAME)@$(APP_ALIAS)] 'build artifacts' cleaned ✅ "

	@rm -rf .pytest_cache
	@echo "[$(APP_NAME)@$(APP_ALIAS)] 'pytest caches' cleaned ✅ "

	@rm -rf .ruff_cache
	@rm -rf .benchmarks
	@rm -rf .mypy_cache
	@echo "[$(APP_NAME)@$(APP_ALIAS)] 'ruff/benchmarks caches' cleaned ✅ "

	@find . -path ./.venv -prune -o -type d -name "__pycache__" -exec rm -rf {} +
	@find . -path ./.venv -prune -o -type f -name ".DS_Store" -delete
	@find . -path ./.venv -prune -o -type f \( -name "*.pyc" -o -name "*.pyo" \) -delete
	@echo "[$(APP_NAME)@$(APP_ALIAS)] 'python caches' cleaned ✅ "

test:
	@uv run pytest

lint:
	@uv run ruff format .
	@uv run ruff check . --fix
	@uv run ruff check .
	@echo "[$(APP_NAME)@$(APP_ALIAS)] 'library' lint checked ✅"

define require_stack
@test -n "$(P)" -a -n "$(A)" -a -n "$(M)" || { echo "usage: make $@ P=<platform> A=<account> M=<module>"; exit 1; }
@test -n "$(PLATFORM_DIR)" || { echo "platform code '$(P)' not found in platforms/*/platform.yml"; exit 1; }
@test -n "$(ACCOUNT_DIR)" || { echo "account code '$(A)' not found in $(PLATFORM_DIR)/accounts"; exit 1; }
@test -n "$(MODULE_DIR)" || { echo "module code '$(M)' not found in $(PLATFORM_DIR)/modules"; exit 1; }
@echo "[$(APP_NAME)@$(APP_ALIAS)] $@ $(STACK) ($(MODULE_DIR))"
endef

deploy:
	$(require_stack)
	@$(PULUMI) up

preview refresh destroy:
	$(require_stack)
	@$(PULUMI) $@

outputs:
	$(require_stack)
	@$(PULUMI) stack output
