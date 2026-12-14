#!/bin/sh
# Teste de estresse na homologação local, com os recursos do servidor previsto.
#
# Uso:   sh scripts/stress_test.sh
# Ajuste: USUARIOS=150 DURACAO=10m ENTRADA_POR_SEGUNDO=10 sh scripts/stress_test.sh
#
# Pré-requisito: a homologação já ter rodado ao menos uma vez (make homologacao).
set -e

ENV_FILE=.env.homologacao
COMPOSE="docker compose --env-file $ENV_FILE -f docker-compose.prod.yml -f docker-compose.stress.yml"
RESULTS=loadtest/resultados
export USUARIOS="${USUARIOS:-100}" DURACAO="${DURACAO:-5m}" ENTRADA_POR_SEGUNDO="${ENTRADA_POR_SEGUNDO:-5}"

if [ ! -f "$ENV_FILE" ]; then
    echo "Rode antes: make homologacao"
    exit 1
fi

echo "==> 1/5 Subindo o ambiente com os limites do servidor (2 vCPUs, 2 GB)"
$COMPOSE up -d --force-recreate db mailpit web scheduler nginx

echo "    Aguardando a aplicação responder..."
tries=0
until $COMPOSE exec -T web python -c "import urllib.request as u; u.urlopen(u.Request('http://nginx/saude/', headers={'Host': 'localhost'}), timeout=5)" > /dev/null 2>&1; do
    tries=$((tries + 1))
    if [ "$tries" -ge 40 ]; then
        $COMPOSE logs --tail 60 web nginx
        exit 1
    fi
    sleep 3
done

echo "==> 2/5 Criando dados e contas de teste"
LOADTEST_USERS=$($COMPOSE exec -T web python manage.py seed_loadtest --confirmar --quiet | tail -n 1)
export LOADTEST_USERS

mkdir -p "$RESULTS"
chmod 777 "$RESULTS"
rm -f "$RESULTS"/estresse* "$RESULTS"/recursos.csv

echo "==> 3/5 Registrando o uso de CPU e memória a cada 5 segundos"
CONTAINERS=$($COMPOSE ps -q db web scheduler nginx | tr '\n' ' ')
(
    echo "momento;container;cpu;memoria" > "$RESULTS/recursos.csv"
    while true; do
        docker stats --no-stream --format "$(date +%H:%M:%S);{{.Name}};{{.CPUPerc}};{{.MemUsage}}" $CONTAINERS >> "$RESULTS/recursos.csv" 2>/dev/null || true
        sleep 5
    done
) &
STATS_PID=$!
trap 'kill $STATS_PID 2>/dev/null || true' EXIT

echo "==> 4/5 Simulando $USUARIOS usuários por $DURACAO"
$COMPOSE --profile stress run --rm loadtest

kill $STATS_PID 2>/dev/null || true

echo "==> 5/5 Resumo"
python3 scripts/stress_report.py "$RESULTS"
echo
echo "Relatório completo: $RESULTS/estresse.html"
