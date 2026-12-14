#!/bin/sh
# Inicialização da aplicação em produção (e na homologação local).
# Cada passo falha alto: se algo estiver errado, o container não sobe.
set -e

echo "==> Verificando as configurações de produção"
python manage.py check --deploy --fail-level "${DEPLOY_CHECK_FAIL_LEVEL:-ERROR}"

echo "==> Aplicando migrações"
python manage.py migrate --noinput

echo "==> Coletando arquivos estáticos"
python manage.py collectstatic --noinput

echo "==> Iniciando o Gunicorn"
exec gunicorn config.wsgi:application -c gunicorn.conf.py
