# Forwards every target to the app makefile, with this module's P and M filled in
APP_ROOT := $(abspath ../../../..)
CODE_SED := s/^  code: *"\{0,1\}\([^" ]*\).*/\1/p
P := $(shell sed -n '$(CODE_SED)' ../../platform.yml | head -1)
M := $(shell sed -n '$(CODE_SED)' module.yml | head -1)

.DEFAULT_GOAL := help
.PHONY: help

help:
	@echo "usage: make <deploy|preview|refresh|destroy|outputs> A=<account>   (P=$(P) M=$(M))"

%:
	@$(MAKE) --no-print-directory -C $(APP_ROOT) $@ P=$(P) A=$(A) M=$(M)
