.PHONY: check format lint test package
PYTHON := .venv/bin/python

check: lint test

format:
	.venv/bin/ruff format .
	.venv/bin/ruff check --fix .

lint:
	.venv/bin/ruff format --check .
	.venv/bin/ruff check .

test:
	$(PYTHON) -c 'import dify_plugin; import pytest; raise SystemExit(pytest.main())'

package:
	@test -n "$(DIFY_CLI)" || (echo "Set DIFY_CLI to the official Dify CLI path"; exit 1)
	$(DIFY_CLI) plugin package . -o "$(PACKAGE_OUTPUT)"
