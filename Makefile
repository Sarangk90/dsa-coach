.PHONY: test lint format typecheck check run web dashboard frontend-build test-e2e clean

test:
	pytest
lint:
	ruff check . --fix
format:
	ruff format .
typecheck:
	mypy dsa_coach/
check: lint format typecheck test
run:
	python coach.py
web:
	python coach.py web
dashboard:
	python coach.py dashboard
frontend-build:
	cd frontend && npm run build
test-e2e:
	cd frontend && npm run test:e2e
clean:
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null; true
	rm -rf .pytest_cache .mypy_cache .ruff_cache .coverage
