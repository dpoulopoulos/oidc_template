.PHONY: help
help:
	@echo "Available commands:"
	@echo "  make dev        - Build and start the stack, reloading on code changes"
	@echo "  make stop       - Stop the stack"
	@echo "  make clean      - Stop the stack and remove its containers, volumes and images"
	@echo "  make logs       - Follow the backend logs"
	@echo "  make format     - Format the Python code"
	@echo "  make lint       - Run mypy and ruff"
	@echo "  make test-unit  - Start Postgres and run the tests against it, with coverage"

# Compose reads .env, which is not committed. Fail early with a clear message.
.PHONY: check-env
check-env:
	@test -f .env || { echo ".env is missing. Create it with: cp .env.example .env"; exit 1; }

.PHONY: dev
dev: check-env
	docker compose up --build --watch

.PHONY: stop
stop:
	docker compose down

.PHONY: clean
clean:
	docker compose down --rmi local -v

.PHONY: logs
logs:
	docker compose logs -f backend

.PHONY: format
format:
	bash ./backend/scripts/format.sh

.PHONY: lint
lint:
	bash ./backend/scripts/lint.sh

# The tests run against a real database. They create their own test database on
# the Postgres server from .env, and drop it at the end.
.PHONY: test-unit
test-unit: check-env
	docker compose up -d --wait db
	bash ./backend/scripts/test.sh
