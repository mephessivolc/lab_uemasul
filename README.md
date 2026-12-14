# Sistema de Controladoria de Laboratórios — UEMASUL

Controle de inventário, empréstimos de equipamentos e (Fase 2) reservas de uso
dos laboratórios. As regras de negócio estão em
[`docs/especificacao.md`](docs/especificacao.md): toda mudança de regra é feita
primeiro na especificação e depois no código.

**Stack:** Python 3.14 · Django 6.1 · PostgreSQL 17 · Bootstrap 5

## Primeiros passos (Docker — recomendado)

Pré-requisito: [Docker Desktop](https://www.docker.com/products/docker-desktop/)
(Windows/macOS) ou Docker Engine com o plugin Compose (Linux).

```bash
python scripts/generate_env.py   # gera o .env com segredos aleatórios
docker compose up --build        # sobe aplicação, banco e Mailpit
```

Em outro terminal, crie o administrador:

```bash
docker compose exec web python manage.py createsuperuser
```

O comando pede e-mail, nome completo, CPF (somente números) e celular com DDD
(somente números). O login no sistema é feito com o e-mail ou o CPF.

| Serviço | Endereço |
|---|---|
| Aplicação | http://localhost:8000 |
| Rotinas automáticas | serviço `scheduler` (a cada minuto) |
| Painel administrativo | http://localhost:8000/admin/ |
| E-mails capturados (Mailpit) | http://localhost:8025 |
| Verificação de saúde | http://localhost:8000/saude/ |

Em desenvolvimento, **nenhum e-mail é enviado de verdade**: todos aparecem no Mailpit.

> **Linux:** o container roda com o usuário de UID 1000. Se o seu usuário tiver
> outro UID e aparecerem erros de permissão ao gerar migrações, rode
> `id -u` e ajuste o UID no `Dockerfile`.

## Comandos do dia a dia

Com `make` (Linux/macOS) ou o comando equivalente:

| Tarefa | make | Comando |
|---|---|---|
| Subir o ambiente | `make up` | `docker compose up --build` |
| Parar | `make down` | `docker compose down` |
| Rodar os testes | `make test` | `docker compose exec web pytest` |
| Cobertura de testes | `make coverage` | `docker compose exec web sh -c "coverage run -m pytest && coverage report -m"` |
| Verificar o padrão do código | `make lint` | `docker compose exec web ruff check .` |
| Formatar o código | `make format` | `docker compose exec web sh -c "ruff format . && ruff check --fix ."` |
| Criar migrações | `make makemigrations` | `docker compose exec web python manage.py makemigrations` |
| Aplicar migrações | `make migrate` | `docker compose exec web python manage.py migrate` |
| Shell do Django | `make shell` | `docker compose exec web python manage.py shell` |

## Sem Docker

Requer Python 3.14 e um PostgreSQL acessível.

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements/dev.txt
cp .env.example .env                 # ajuste DB_HOST=localhost e EMAIL_HOST
python manage.py migrate
python manage.py runserver
pytest
```

## Arquivo .env

O `.env` é gerado por `scripts/generate_env.py`. A `SECRET_KEY`, a senha do banco
e (em produção) o caminho do painel administrativo são gerados localmente pelo
gerador criptográfico do sistema operacional, sem acesso à rede e sem exibir
nenhum segredo no terminal. O arquivo é criado com permissão 600.

```bash
python scripts/generate_env.py                                   # desenvolvimento
python scripts/generate_env.py --prod --hosts lab.uemasul.edu.br # produção
python scripts/generate_env.py --help                            # todas as opções
```

- O script não sobrescreve um `.env` existente sem `--force`.
- O PostgreSQL do Docker só aplica a senha na **primeira** inicialização do
  volume. Se gerar um novo `.env` depois, siga o aviso exibido pelo script.
- Se a TI fornecer um banco com senha já definida, use `--db-password` e
  `--db-host`.
- Guarde uma cópia do `.env` de produção em um cofre de senhas.

O `.env.example` continua como referência das variáveis existentes.

## Rotinas automáticas

Lembretes, expiração de pedidos parados, bloqueio por atraso e reenvio de
e-mails rodam pelo comando `python manage.py run_scheduled_tasks`. No Docker
Compose, o serviço `scheduler` o executa a cada minuto. Fora do Docker,
agende-o no cron, por exemplo:

```
* * * * * cd /caminho/do/projeto && python manage.py run_scheduled_tasks
```

Para rodar uma vez manualmente: `docker compose exec web python manage.py run_scheduled_tasks`.

## Homologação local (ambiente de produção)

Antes de publicar no servidor, rode `make homologacao`: constrói a imagem de
produção, executa os testes dentro dela, sobe o sistema com as configurações de
produção em http://localhost:8080 e verifica se está respondendo. Detalhes em
[`docs/homologacao.md`](docs/homologacao.md).

Para medir o comportamento com os recursos do servidor previsto (2 vCPUs e
2 GB de RAM) sob 100 usuários simultâneos: `make estresse` — veja
[`docs/teste-de-estresse.md`](docs/teste-de-estresse.md).

## Desempenho e segurança

Medidas implementadas, dimensionamento do servidor, configuração do Nginx e
teste de carga: [`docs/desempenho-e-seguranca.md`](docs/desempenho-e-seguranca.md).

## Login com Google

Opcional. Veja [`docs/login-google.md`](docs/login-google.md) para criar o
cliente OAuth e preencher `GOOGLE_CLIENT_ID` e `GOOGLE_CLIENT_SECRET` no `.env`.

## Configurações por ambiente

| Módulo | Uso |
|---|---|
| `config.settings.dev` | Desenvolvimento (padrão do `manage.py`) |
| `config.settings.test` | Testes (definido no `pyproject.toml`) |
| `config.settings.prod` | Produção (padrão do `wsgi.py`/`asgi.py`) |

Toda configuração sensível vem de variáveis de ambiente; veja `.env.example`.
Em produção, gere uma `SECRET_KEY` própria e use um `ADMIN_URL` não óbvio.

## Estrutura

```
config/            configurações, urls, wsgi/asgi
apps/
  core/            modelos base, páginas gerais, verificação de saúde
  accounts/        usuário, login (e-mail/CPF/username), autocadastro, confirmação,
                   perfil, senhas, bloqueio por tentativas, login com Google,
                   verificação em duas etapas e políticas de login por papel
  organization/    centros, cursos, laboratórios, papéis por escopo e políticas
  inventory/       equipamentos, unidades, categorias, livro de movimentações,
                   alterações pendentes, transferências e importação por planilha
  loans/           requisições (carrinho), pedidos por laboratório, termo em PDF,
                   devolução, ocorrências e bloqueios
  notifications/   e-mails por evento (com registro), lembretes e rotinas automáticas
  audit/           registro de alterações com autor, valores anteriores e novos
templates/         layout base (Bootstrap 5) e páginas de erro
static/            CSS próprio
requirements/      dependências fixadas (base, dev, prod)
scripts/           utilitários (ex.: geração do .env)
docs/              especificação e documentos técnicos
```

Os apps `reports` e `scheduling` entram nas próximas etapas (especificação, seção 18).

## Convenções

- **Código em inglês** (classes, campos, variáveis); **interface em português**
  (rótulos, mensagens, e-mails, URLs visíveis).
- Regras de negócio em `services.py`; permissões em `policies.py`; views finas.
- Nenhum registro é apagado do banco: remover significa inativar.
- Toda regra nova vem acompanhada de testes.
- Branch de trabalho: `refatoracao`; o código antigo fica na branch `legado`
  apenas como referência.
