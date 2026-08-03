.PHONY: setup letta up responses down logs verify clean

setup:
	./scripts/setup.sh

letta:
	./scripts/start-letta.sh

up:
	docker compose up -d

responses:
	docker compose -f compose.yaml -f compose.responses.yaml up -d --force-recreate

down:
	docker compose down

logs:
	docker compose logs -f openwebui

verify:
	./scripts/verify.sh

clean:
	docker compose down -v
	rm -rf .env .secrets
