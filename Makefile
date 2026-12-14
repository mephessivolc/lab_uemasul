# Atalhos para o ambiente Docker. No Windows sem "make", use os comandos
# equivalentes descritos no README.

.PHONY: up down build logs shell migrate makemigrations superuser test coverage lint format deploy-check audit homologacao homologacao-down homologacao-superuser estresse

up:
	docker compose up --build

down:
	docker compose down

logs:
	docker compose logs -f web

shell:
	docker compose exec web python manage.py shell

migrate:
	docker compose exec web python manage.py migrate

makemigrations:
	docker compose exec web python manage.py makemigrations

superuser:
	docker compose exec web python manage.py createsuperuser

test:
	docker compose exec web pytest

coverage:
	docker compose exec web sh -c "coverage run -m pytest && coverage report -m"

lint:
	docker compose exec web ruff check .

format:
	docker compose exec web sh -c "ruff format . && ruff check --fix ."

deploy-check:
	docker compose run --rm -e DJANGO_SETTINGS_MODULE=config.settings.prod web python manage.py check --deploy

audit:
	docker compose run --rm web sh -c "pip install pip-audit && pip-audit -r requirements/base.txt"

# Homologação local: imagem e configurações de produção (docs/homologacao.md)
HOMOLOG = docker compose --env-file .env.homologacao -f docker-compose.prod.yml

homologacao:
	sh scripts/verify_production.sh

homologacao-superuser:
	$(HOMOLOG) exec web python manage.py createsuperuser

homologacao-down:
	$(HOMOLOG) down

# Teste de estresse com os recursos do servidor previsto (docs/teste-de-estresse.md)
estresse:
	sh scripts/stress_test.sh
