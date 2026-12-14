# Homologação local: testar o ambiente de produção antes de publicar

O ambiente de desenvolvimento (`docker-compose.yml`) é diferente do de
produção: usa o servidor de desenvolvimento do Django, `DEBUG` ligado, a pasta
do projeto montada dentro do container e ferramentas de teste instaladas.

A homologação local (`docker-compose.prod.yml`) roda o **ambiente de
produção na sua máquina**, antes de ir para o servidor:

| | Desenvolvimento | Homologação local | Servidor de produção |
|---|---|---|---|
| Imagem | com ferramentas de teste | **produção** | **produção** |
| Código | pasta montada | **copiado para a imagem** | **copiado para a imagem** |
| Configurações | `dev` | **`prod`** | **`prod`** |
| Servidor | runserver | **Nginx + Gunicorn** | **Nginx + Gunicorn** |
| Banco | PostgreSQL de dev | PostgreSQL próprio | PostgreSQL da hospedagem |
| HTTPS | não | não (http://localhost:8080) | sim |

A única diferença intencional para o servidor real é a falta de HTTPS, por
rodar em `localhost`. Por isso, só na homologação, o redirecionamento para
HTTPS e os cookies exclusivos de HTTPS ficam desligados (`docker-compose.prod.yml`).

## Como rodar

```bash
make homologacao          # ou: sh scripts/verify_production.sh
```

O roteiro faz, em ordem, e para no primeiro erro:

1. **Gera o `.env.homologacao`** na primeira vez (senhas aleatórias, uso local).
   Requer Python 3 na máquina; sem ele, gere com:
   `docker run --rm -v "$PWD":/app -w /app python:3.14-slim python scripts/generate_env.py --prod --hosts localhost --output .env.homologacao`
2. **Constrói a imagem de produção** e uma imagem de teste derivada dela
   (mesmo código e mesmas bibliotecas, mais o pytest).
3. **Roda todos os testes dentro dessa imagem**, contra um PostgreSQL 17.
4. **Sobe o sistema como em produção**: `check --deploy`, migrações,
   `collectstatic` com arquivos versionados, Gunicorn com pool de conexões, o
   serviço de rotinas e o **Nginx** na frente, servindo estáticos e mídia e
   aplicando os limites por IP.
5. **Verifica a instância em execução** (`scripts/smoke_test.py`), direto na
   aplicação e **pelo Nginx**: saúde da aplicação e do banco, páginas
   principais, arquivos estáticos, página 404 e cabeçalhos de segurança.

Ao final:

| Serviço | Endereço |
|---|---|
| Sistema | http://localhost:8080 |
| E-mails capturados | http://localhost:8026 |
| Painel administrativo | `http://localhost:8080/<ADMIN_URL>` (valor em `.env.homologacao`) |

Para criar um administrador e navegar: `make homologacao-superuser`.
Para desligar: `make homologacao-down` (os dados da homologação ficam guardados
em volumes próprios; para apagá-los, acrescente `-v` ao comando `down`).

## Comandos avulsos

Sempre com `--env-file`, para que o banco use a mesma senha da aplicação:

```bash
docker compose --env-file .env.homologacao -f docker-compose.prod.yml logs -f web
docker compose --env-file .env.homologacao -f docker-compose.prod.yml --profile tests run --rm tests
```

## O que fazer com o resultado

- **Tudo passou:** o código e a imagem estão prontos para o servidor.
- **Falha nos testes (passo 3):** problema de código ou de biblioteca; o mesmo
  aconteceria em produção.
- **Falha ao subir (passo 4) ou na verificação (passo 5):** problema de
  configuração de produção (variáveis, estáticos, banco). Veja o log com
  `docker compose --env-file .env.homologacao -f docker-compose.prod.yml logs web`.

## No servidor real

O servidor usa a mesma imagem e o mesmo `scripts/start_production.sh`. Depois
de publicar, rode a mesma verificação dentro do container:

```bash
python scripts/smoke_test.py
```

O teste de carga (`loadtest/locustfile.py`) também pode ser apontado para a
homologação: `--host http://localhost:8080`. Como todo o tráfego do teste sai
de uma única máquina, o limite por IP do Nginx (10 requisições/s) vai barrá-lo.
Para medir a capacidade, suba com limites altos e desligue o limite da
aplicação:

```bash
echo "RATE_LIMIT_ENABLED=False" >> .env.homologacao
NGINX_RATE=1000r/s docker compose --env-file .env.homologacao -f docker-compose.prod.yml up -d
```

(Volte os valores ao terminar.)

## Nginx

As configurações ficam em `deploy/nginx/`:

| Arquivo | Uso |
|---|---|
| `http.conf.template` | Homologação local (http://localhost:8080) |
| `https.conf.template` | Servidor de produção, com certificado |
| `snippets/lab_common.conf` | Regras comuns: limites, tamanho de envio, estáticos, mídia |
| `snippets/lab_proxy.conf` | Encaminhamento para o Gunicorn |

Os valores entre `${...}` vêm do ambiente do container (`NGINX_SERVER_NAME`,
`NGINX_UPSTREAM`, `NGINX_RATE`, `NGINX_LOGIN_RATE` e, no HTTPS, `NGINX_CERT`
e `NGINX_CERT_KEY`). Os termos assinados (mídia privada) **nunca** são
montados no Nginx.

Para testar uma alteração no Nginx sem refazer tudo:

```bash
docker compose --env-file .env.homologacao -f docker-compose.prod.yml up -d --force-recreate nginx
docker compose --env-file .env.homologacao -f docker-compose.prod.yml exec nginx nginx -t
docker compose --env-file .env.homologacao -f docker-compose.prod.yml exec -T web python scripts/smoke_test.py http://nginx
```

## Relatório dos testes para documentos

Para anexar os resultados a um documento (por exemplo, o pedido de registro
do software), gere os relatórios na imagem de produção e depois a tabela:

```bash
mkdir -p relatorios && chmod 777 relatorios
docker compose --env-file .env.homologacao -f docker-compose.prod.yml --profile tests build tests
docker compose --env-file .env.homologacao -f docker-compose.prod.yml --profile tests run --rm \
  -v "$PWD/relatorios:/app/relatorios" tests \
  sh -c "coverage run -m pytest --create-db -p no:cacheprovider -v --junitxml=relatorios/testes.xml | tee relatorios/testes.txt; \
         coverage report > relatorios/cobertura.txt; coverage html -d relatorios/cobertura"

git archive --format=zip HEAD -o codigo-fonte.zip
python3 scripts/test_report.py --codigo codigo-fonte.zip
```

Resultado em `relatorios/relatorio-testes.md`: data, versão (commit), resumo
digital SHA-512 do código, ambiente, totais, cobertura e tabela por módulo.
