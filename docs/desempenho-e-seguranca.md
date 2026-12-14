# Desempenho e segurança

Este documento reúne as medidas implementadas e o que a hospedagem precisa
oferecer. Os números são estimativas a confirmar com o teste de carga
(`loadtest/locustfile.py`).

## Dimensionamento (100 usuários simultâneos)

Usuários simultâneos não fazem requisições o tempo todo: entre um clique e
outro há leitura e preenchimento. Para 100 usuários, os picos ficam em torno
de 10 a 20 requisições por segundo.

| Componente | Configuração padrão | Memória aproximada |
|---|---|---|
| Aplicação (Gunicorn) | 3 processos × 4 threads (`gunicorn.conf.py`) | 400–600 MB |
| PostgreSQL 17 | ajustes abaixo | 300–500 MB |
| Rotinas automáticas (`scheduler`) | 1 processo, a cada minuto | ~120 MB |
| Nginx | proxy, HTTPS e arquivos estáticos | ~20 MB |

**Servidor sugerido:** 2 vCPUs, 2 GB de RAM, 20 GB de disco (SSD), Linux.
Com 4 GB de RAM há folga para crescer para outros centros.

Variáveis para ajuste fino (no `.env`, sem mudar código): `GUNICORN_WORKERS`,
`GUNICORN_THREADS`, `GUNICORN_TIMEOUT`, `DB_POOL_MIN`, `DB_POOL_MAX`.
Regra prática: `GUNICORN_WORKERS = 2 × vCPUs − 1`, e `DB_POOL_MAX` igual ao
número de threads por processo.

### PostgreSQL para um servidor de 2 GB

```
shared_buffers = 256MB
effective_cache_size = 768MB
work_mem = 8MB
maintenance_work_mem = 64MB
max_connections = 50
```

O sistema usa a extensão **pg_trgm** (busca por trechos do nome, com índice).
O usuário do banco precisa poder criá-la na primeira migração; se a TI não
permitir, peça que o administrador do banco execute uma vez:

```sql
CREATE EXTENSION IF NOT EXISTS pg_trgm;
```

## Medidas de desempenho implementadas

- **Permissões lidas uma vez por requisição:** os papéis do usuário são
  carregados uma única vez e reaproveitados em toda a página.
- **Busca sem acentos com índice** (`search_text` + pg_trgm): "optica" encontra
  "Óptica", sem varrer a tabela inteira.
- **Índices** nos filtros mais usados (movimentações por equipamento e data,
  fila de e-mails).
- **E-mails em segundo plano:** a ação do usuário só registra o e-mail; o
  serviço `scheduler` envia a cada minuto. A tela não espera o servidor de
  e-mail (`EMAIL_DELIVERY=queue`).
- **Pool de conexões** com o PostgreSQL em produção (`DB_POOL=True`).
- **Cache de 60 s da lista pública** para visitantes sem login
  (`PUBLIC_LIST_CACHE_SECONDS`).
- **Arquivos estáticos locais**, comprimidos e com cache longo (WhiteNoise).
- **Gunicorn** com threads, tempo limite e reciclagem de processos.

## Medidas de segurança implementadas

- **Política de Segurança de Conteúdo (CSP):** o navegador só executa scripts
  servidos pelo próprio sistema; não há JavaScript embutido no HTML.
- **Bootstrap servido localmente** (sem CDN de terceiros).
- **Limites de requisições:** geral (`RATE_LIMIT_PER_MINUTE`, padrão 120 por
  usuário ou IP) e específicos para autocadastro, recuperação de senha,
  carrinho, envio de termo e importação. Ao exceder, a pessoa vê uma página
  pedindo para aguardar (código 429).
- **Envios de arquivos:** fotos só em JPG/PNG/WebP até 5 MB, conteúdo conferido
  como imagem e limite de pixels; planilhas até 5 MB, com proteção contra
  arquivos compactados que "explodem" ao abrir; termos em PDF até 10 MB.
- **Formulários enviados uma única vez** (clique duplo não repete a ação).
- **Cabeçalhos:** HSTS, `X-Frame-Options: DENY`, `nosniff`,
  `Referrer-Policy`, `Permissions-Policy`, `Cross-Origin-Resource-Policy`.
- **Registro de eventos de segurança** no logger `apps.security`.
- Já existentes: CSRF, bloqueio de login, duas etapas, login institucional,
  permissões por objeto, armazenamento privado dos termos, auditoria e painel
  administrativo em caminho aleatório.

## Na hospedagem

1. **Nginx na frente da aplicação** — configurações prontas em `deploy/nginx/`
   (`http.conf.template` na homologação, `https.conf.template` no servidor),
   com HTTPS, limite de requisições por IP (barreira principal contra abuso),
   tamanho máximo de envio e arquivos estáticos. Veja `docs/homologacao.md`.
2. Com o Nginx repassando o IP real, defina `TRUST_X_FORWARDED_FOR=True` e
   `FORWARDED_ALLOW_IPS` com o IP do proxy.
3. Ataques distribuídos (milhares de máquinas) devem ser contidos pela
   infraestrutura de rede da universidade (firewall/proxy).
4. Backup diário do banco e da pasta de mídia privada (termos assinados).

## Verificações periódicas

```bash
# Configurações de produção
docker compose run --rm -e DJANGO_SETTINGS_MODULE=config.settings.prod web \
    python manage.py check --deploy

# Vulnerabilidades conhecidas nas dependências
docker compose run --rm web sh -c "pip install pip-audit && pip-audit -r requirements/base.txt"
```

## Teste de carga

Instruções no início de `loadtest/locustfile.py`. Referência de aceitação para
100 usuários: 95% das páginas em menos de 1 segundo e nenhuma falha.
