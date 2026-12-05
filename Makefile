.PHONY: install install-dev backend frontend test test-backend

install:
	cd backend && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
	cd frontend && npm ci

install-dev:
	cd backend && .venv/bin/pip install -r requirements-dev.txt

backend:
	cd backend && ./run.sh

frontend:
	cd frontend && npm run dev

test-backend:
	cd backend && .venv/bin/python -m pytest tests/ -q

test: test-backend
