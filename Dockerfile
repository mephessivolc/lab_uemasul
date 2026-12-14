# Imagem única para todos os ambientes, em estágios:
#   production (padrão)  apenas as dependências de execução
#   test                 production + ferramentas de teste, com o MESMO código
#                        e as MESMAS bibliotecas que vão para produção
FROM python:3.14-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# "dev" (docker-compose.yml) instala também as ferramentas de teste;
# "prod" apenas o necessário.
ARG REQUIREMENTS=prod

WORKDIR /app

COPY requirements/ requirements/
RUN pip install -r requirements/${REQUIREMENTS}.txt

COPY . .

# Pastas de arquivos já criadas com o dono correto (os volumes herdam a permissão).
RUN useradd --create-home --uid 1000 app \
    && mkdir -p /app/media /app/private_media /app/staticfiles \
    && chown -R app:app /app
USER app

EXPOSE 8000

CMD ["gunicorn", "config.wsgi:application", "-c", "gunicorn.conf.py"]


# Testes sobre a imagem de produção (docker-compose.prod.yml, serviço "tests").
FROM base AS test
USER root
RUN pip install -r requirements/dev.txt
USER app
CMD ["pytest", "--create-db", "-p", "no:cacheprovider"]


# Último estágio = alvo padrão do build.
FROM base AS production
