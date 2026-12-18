.PHONY: preload up down logs demo load clean prove

preload:
	docker compose pull
	docker compose build

up:
	docker compose up -d --build
	@echo "Grafana  http://localhost:3000  (anonymous admin)"
	@echo "API      http://localhost:8000/health"

down:
	docker compose down

logs:
	docker compose logs -f app

demo:
	bash scripts/demo.sh

load:
	python3 loadgen/load.py --n 60 --concurrency 4

prove:
	bash scripts/prove.sh

clean:
	docker compose down -v
	rm -f logs/*.jsonl
