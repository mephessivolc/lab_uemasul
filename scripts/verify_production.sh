#!/bin/sh
# Homologação local: constrói a imagem de produção, roda os testes dentro
# dela, sobe o sistema com as configurações de produção e verifica se está
# respondendo. Nada aqui toca no ambiente de desenvolvimento.
#
# Uso: sh scripts/verify_production.sh
set -e

ENV_FILE=.env.homologacao
COMPOSE="docker compose --env-file $ENV_FILE -f docker-compose.prod.yml"

if [ ! -f "$ENV_FILE" ]; then
    echo "==> Gerando $ENV_FILE (segredos aleatórios, uso local)"
    python3 scripts/generate_env.py --prod --hosts localhost --output "$ENV_FILE"
fi

echo "==> 1/4 Construindo as imagens de produção e de teste"
$COMPOSE --profile tests build web tests

echo "==> 2/4 Rodando os testes dentro da imagem de produção"
$COMPOSE --profile tests run --rm tests

echo "==> 3/4 Subindo o sistema com as configurações de produção"
$COMPOSE up -d db mailpit web scheduler nginx

echo "    Aguardando a aplicação responder..."
tries=0
until $COMPOSE exec -T web python -c "import urllib.request as u; u.urlopen(u.Request('http://nginx/saude/', headers={'Host': 'localhost'}), timeout=5)" > /dev/null 2>&1; do
    tries=$((tries + 1))
    if [ "$tries" -ge 30 ]; then
        echo "A aplicação não respondeu. Últimas linhas do log:"
        $COMPOSE logs --tail 60 web nginx
        exit 1
    fi
    sleep 3
done

echo "==> 4/4 Verificação rápida das páginas, estáticos e cabeçalhos"
echo "    Direto na aplicação (Gunicorn):"
$COMPOSE exec -T web python scripts/smoke_test.py http://localhost:8000
echo "    Pelo Nginx (como os usuários acessam):"
$COMPOSE exec -T web python scripts/smoke_test.py http://nginx

echo
echo "Homologação concluída com sucesso."
echo "  Sistema:  http://localhost:8080   (caminho do painel: veja ADMIN_URL em $ENV_FILE)"
echo "  E-mails:  http://localhost:8026"
echo "  Parar:    $COMPOSE down"
