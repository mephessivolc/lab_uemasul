# Teste de estresse com os recursos do servidor

Simula, na sua máquina, o servidor previsto (**2 vCPUs e 2 GB de RAM**)
atendendo dezenas ou centenas de usuários simultâneos, e mede tempo de
resposta, falhas e uso de CPU e memória de cada parte do sistema.

## Como funciona

Sobre a homologação local (`docker-compose.prod.yml`), o arquivo
`docker-compose.stress.yml` limita cada serviço a uma fatia do servidor:

| Serviço | CPU | Memória |
|---|---|---|
| Aplicação (Gunicorn) | 1,25 vCPU | 900 MB |
| PostgreSQL | 0,5 vCPU | 600 MB |
| Rotinas automáticas | 0,15 vCPU | 200 MB |
| Nginx | 0,1 vCPU | 64 MB |
| **Total** | **2 vCPUs** | **~1,8 GB** (o restante fica para o sistema operacional) |

O PostgreSQL sobe com os ajustes sugeridos para 2 GB. Os limites de proteção
(por IP no Nginx e por usuário na aplicação) são aumentados, porque todo o
tráfego sai de uma única máquina e o objetivo é medir a **capacidade**, não a
proteção.

O gerador de carga (Locust) roda em outro container, **sem** esses limites:
ele representa os usuários, não o servidor.

## Como rodar

Pré-requisito: `make homologacao` ter rodado ao menos uma vez.

```bash
make estresse
# ou, com outros parâmetros:
USUARIOS=150 DURACAO=10m ENTRADA_POR_SEGUNDO=10 sh scripts/stress_test.sh
```

O roteiro:

1. recria o ambiente com os limites do servidor;
2. cria dados e contas de teste (`seed_loadtest`: 4 laboratórios, 200
   equipamentos, 30 contas com pedidos em andamento) — **somente na
   homologação local**;
3. registra CPU e memória dos containers a cada 5 segundos;
4. simula os usuários (2/3 visitantes consultando a lista pública e a busca,
   1/3 logados navegando por detalhes, pedidos e carrinho);
5. mostra o resumo e o veredito.

Resultados em `loadtest/resultados/`: `estresse.html` (relatório completo do
Locust, com gráficos), `estresse_stats.csv` e `recursos.csv`.

## Critérios de aceitação

- **95% das respostas em até 1 segundo**;
- **nenhuma falha** (erros 5xx, tempo esgotado, conexão recusada);
- **memória abaixo de 85% do limite** em todos os containers (alerta).

Roteiro sugerido: rode com 50, 100 e 150 usuários. O sistema deve passar com
100 (meta da especificação); o resultado com 150 mostra a folga.

## Como interpretar

| Sintoma | Provável causa | O que ajustar |
|---|---|---|
| CPU da aplicação perto de 125% e tempos subindo | processamento no limite | mais `GUNICORN_WORKERS`/threads ou mais vCPUs |
| Memória da aplicação perto do limite | processos demais para a RAM | menos `GUNICORN_WORKERS` ou mais RAM |
| CPU do PostgreSQL perto de 50% | consultas pesadas | ver as páginas mais lentas no relatório |
| Falhas "502/504" | Gunicorn sem folga ou reiniciando | ver `logs web`; ajustar workers/timeout |
| Poucas páginas muito lentas | consulta específica | enviar o relatório para análise |

## Limites desta simulação

- O processador da sua máquina pode ser mais rápido ou mais lento que o do
  servidor: os limites reproduzem a **quantidade** de CPU, não a velocidade.
  Trate o resultado como estimativa e repita o teste no servidor real antes de
  liberar o uso.
- A rede é local (sem a latência da internet): tempos medidos aqui são o
  tempo de processamento do servidor.
- No Docker Desktop (Windows/macOS), o próprio Docker roda numa máquina
  virtual com recursos definidos nas configurações do Docker Desktop; deixe
  pelo menos 4 vCPUs e 4 GB para ele durante o teste.

Ao terminar: `make homologacao` volta o ambiente ao normal (sem os limites),
e `make homologacao-down` desliga tudo.
