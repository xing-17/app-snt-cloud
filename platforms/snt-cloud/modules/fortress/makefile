# Forwards every target to the app makefile, with this module's P and M filled in

.DEFAULT_GOAL := help
.PHONY: help test

# ==== Coordinates ====
APP_ROOT := $(abspath ../../../..)
CODE_SED := s/^  code: *"\{0,1\}\([^" ]*\).*/\1/p

# $(call code_of,<yml file>): the `code:` value of a yml file
code_of = $(shell sed -n '$(CODE_SED)' $(1) | head -1)

P := $(call code_of,../../platform.yml)
M := $(call code_of,module.yml)

# ==== Targets ====
help:
	@echo "usage: make <bootstrap|deploy|preview|refresh|destroy|outputs> A=<account>   (P=$(P) M=$(M))"
	@echo "       make test   (this module only)"

# Only this module's tests, not the whole app
test:
	@$(MAKE) --no-print-directory -C $(APP_ROOT) test T=$(CURDIR)

%:
	@$(MAKE) --no-print-directory -C $(APP_ROOT) $@ P=$(P) A=$(A) M=$(M) NODE=$(NODE) OUT=$(OUT)
