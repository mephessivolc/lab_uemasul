# Especificação — Sistema de Controladoria de Laboratórios (UEMASUL)

| | |
|---|---|
| **Versão** | 1.8 |
| **Data** | 23/09/2026 |
| **Stack** | Python 3.14 · Django 6.1.1 · PostgreSQL |
| **Local no repositório** | `docs/especificacao.md` |

---

## 0. Sobre este documento

Este documento é o contrato funcional do sistema. Toda regra de negócio implementada deve estar aqui, e toda mudança de regra deve ser feita aqui primeiro (em commit próprio) e depois no código.

**Convenções**

- **Código em inglês** (classes, campos, variáveis, nomes de URL internos). **Interface em português** (rótulos, mensagens, e-mails, URLs visíveis como `/emprestimos/`).
- A versão 1.0 consolida todas as decisões do levantamento, inclusive as propostas feitas durante a análise e aceitas. Novas regras ou mudanças entram como novas versões (seção 20).
- "Deletar" nunca significa exclusão física. **Nenhum registro é apagado do banco.** Remover = inativar (deixa de aparecer em buscas e listagens).

---

## 1. Visão geral e escopo

Sistema web para controle de laboratórios de uma universidade pública, inicialmente no Centro de Ciências Exatas (cursos de Biologia, Física, Química e Matemática; previsão inicial de 4 laboratórios), com estrutura preparada para expansão a outros centros.

**Fase 1 — Equipamentos (prioridade atual)**
Cadastro de usuários, estrutura organizacional, inventário por quantidade, fluxo de empréstimo com etapas de verificação e aprovação, notificações por e-mail, auditoria e relatórios.

**Fase 2 — Calendário de uso dos laboratórios (implementação posterior)**
Requisição e reserva do espaço físico dos laboratórios, com reservas recorrentes, calendário acadêmico e publicação no Google Calendar institucional. Especificada na seção 16.

**Fora do escopo atual**

- Agendamento de equipamentos com período futuro (pode ser implementado depois, reaproveitando a estrutura da Fase 2).
- Notificações por WhatsApp (o telefone é apenas contato; a camada de notificações fica preparada para novos canais).
- Controle individual por unidade/patrimônio (o controle é por quantidade).

---

## 2. Glossário

| Termo (interface) | Nome no código | Definição |
|---|---|---|
| Usuário | `User` | Qualquer pessoa cadastrada. Por padrão, todo usuário é "usuário comum". |
| Perfil complementar | `Profile` | Dados opcionais do usuário (relação 1-para-1). |
| Centro | `Center` | Unidade acadêmica que agrupa cursos. |
| Curso | `Course` | Curso de graduação; agrupa laboratórios. |
| Laboratório | `Laboratory` | Pertence a exatamente um curso. |
| Atribuição de papel | `RoleAssignment` | Liga um usuário a um papel dentro de um escopo (centro, curso ou laboratório). |
| Administrador | `SYSTEM_ADMIN` | Papel global com todas as permissões. |
| Diretor de centro | `CENTER_DIRECTOR` | Gestão de papéis dentro do centro. |
| Diretor de curso | `COURSE_DIRECTOR` | Substituto do professor responsável nos laboratórios do curso. |
| Professor responsável | `LAB_PROFESSOR` | Responsável por um laboratório. |
| Bolsista de laboratório | `LAB_ASSISTANT` | Operação de equipamentos de um laboratório. |
| Bolsista de centro | `CENTER_ASSISTANT` | Operação de reservas de todos os laboratórios do centro (Fase 2). |
| Bolsista de curso | `COURSE_ASSISTANT` | Operação de reservas dos laboratórios do curso (Fase 2). |
| Equipamento | `Equipment` | Item do inventário, controlado por quantidade. |
| Categoria | `EquipmentCategory` | Classificação que define o comportamento do item (durável, kit, consumível). |
| Unidade de medida | `UnitOfMeasure` | Unidade em que as quantidades de um equipamento são registradas (un, L, mL, g, m...). |
| Movimentação | `StockMovement` | Registro imutável de toda alteração de quantidade. |
| Alteração pendente | `EquipmentChangeRequest` | Alteração feita por bolsista aguardando aprovação do professor. |
| Transferência | `TransferRequest` | Pedido de um professor para transferir equipamento de outro laboratório para o seu. |
| Requisição | `LoanRequest` | Pedido do usuário; pode conter itens de vários laboratórios. |
| Pedido por laboratório | `LabLoan` | Parte da requisição referente a um laboratório; tem fluxo próprio. |
| Item do pedido | `LoanItem` | Equipamento + quantidade solicitada/aprovada. |
| Ocorrência | `Occurrence` | Registro de dano ou falta na devolução. |
| Bloqueio | `UserBlock` | Impedimento do usuário de fazer novas requisições. |
| Motivo padrão | `ReasonTemplate` | Texto padrão de justificativa, editável no momento do uso. |
| Parâmetro | `SystemSetting` | Valor configurável de regra de negócio. |
| Reserva | `Booking` | Uso do espaço do laboratório (Fase 2). |
| Série de reservas | `BookingSeries` | Conjunto de reservas recorrentes (Fase 2). |

---

## 3. Estrutura organizacional

```
Centro ──< Curso ──< Laboratório ──< Equipamento
```

- Um **curso** pertence a exatamente um centro.
- Um **laboratório** pertence a exatamente um curso (regra da universidade: sem compartilhamento entre cursos).
- Apenas o **ADM** cria, edita e inativa centros, cursos e laboratórios.
- Cada centro tem um **diretor de centro**, nomeado pelo ADM.

---

## 4. Usuários e cadastro

### 4.1 Dados

**`User` (dados principais — obrigatórios)**

| Campo | Regra |
|---|---|
| `full_name` | Nome completo (campo único, não dividido em nome/sobrenome). |
| `cpf` | Único, validado pelos dígitos verificadores, armazenado só com números e exibido formatado. |
| `email` | Único (sem diferenciar maiúsculas). **Identifica o cadastro** e é usado no login. |
| `phone` | Celular/WhatsApp. |
| `nickname` | Apelido, **opcional** e não único, só para exibição interna. Vazio = primeiro nome. |

**`Profile` (1-para-1 — opcionais)**: número acadêmico (`academic_number`), local de trabalho (`workplace`). Novos campos complementares entram aqui, sem alterar `User`.

### 4.2 Login

Dois métodos convivem, e o **login tradicional está disponível para todos**:

1. **Login tradicional:** **e-mail ou CPF** + senha. Recuperação de senha por e-mail.
   - Não há nome de usuário: o **e-mail** identifica o cadastro. Para exibição interna (barra de navegação, saudações), usa-se o **apelido**, opcional e não único; sem apelido, vale o primeiro nome. Documentos, auditoria e relatórios usam o nome completo.
   - **Bloqueio temporário:** 5 falhas para a mesma identificação em 15 minutos bloqueiam novas tentativas para ela; 20 falhas vindas do mesmo IP no mesmo período bloqueiam o IP. Um login bem-sucedido zera a contagem. O bloqueio vale também para o painel administrativo, e as tentativas ficam registradas.
2. **Login com Google:** apenas contas **institucionais** do Google Workspace da universidade (domínio configurável, ex.: `@uemasul.edu.br`). O sistema recebe do Google somente nome, e-mail e identificador da conta.

**Primeiro acesso pelo Google sem cadastro:** o sistema abre o formulário de cadastro com nome e e-mail preenchidos e solicita CPF e telefone. O cadastro segue a regra do autocadastro (pendente de confirmação, seção 4.3).

**Ligação com cadastro existente**
- **Automática:** se o e-mail da conta Google institucional for igual ao e-mail do cadastro.
- **Manual:** o usuário entra pelo login tradicional e liga a conta Google no próprio perfil. Usado, por exemplo, por quem se cadastrou com e-mail pessoal ou por um bolsista externo que passou a ter conta institucional.

**Políticas de acesso por papel (configuráveis pelo ADM, todas desativadas por padrão)**

| Papel | Pode ser obrigado a usar Google institucional | Pode ser obrigado a usar verificação em duas etapas |
|---|---|---|
| ADM, diretor de centro, diretor de curso, professor responsável, bolsista de laboratório | Sim | Sim |
| Bolsista de centro, bolsista de curso (podem ser externos à universidade) | **Não** | Sim |
| Usuário comum | Não | Não (opcional, por escolha do usuário) |

- **Verificação em duas etapas:** código gerado por aplicativo autenticador no celular (Google Authenticator, Microsoft Authenticator e similares), disponível para qualquer usuário que queira ativá-la. Oferece a quem não tem conta institucional uma proteção equivalente à do Workspace.
- Quando um papel exige Google institucional, a pessoa com esse papel não consegue entrar pelo login tradicional; quando exige duas etapas, o login tradicional pede o código após a senha.
- Um usuário com mais de um papel segue a política **mais restritiva** entre eles.
- Desativação da conta institucional (ex.: desligamento da universidade) impede o login pelo Google, mas o cadastro e o histórico permanecem intactos.
- Evolução futura possível: login gov.br (exige adesão formal da instituição).

**Detalhes de implementação (etapa 3c)**
- O login com Google **não pede** a verificação em duas etapas do sistema: a conta institucional já é protegida pelo Workspace. A verificação em duas etapas vale para o login com senha.
- Enquanto o login com Google não estiver configurado (credenciais ausentes), a exigência de Google obrigatório fica **sem efeito**, para que ninguém perca o acesso.
- A entrada do **painel administrativo** passa pela tela de login do sistema, de modo que bloqueios, políticas por papel e verificação em duas etapas valem também ali.
- No primeiro acesso pelo Google, o **e-mail vem do Google e não pode ser alterado**; a pessoa informa CPF, telefone e usuário, e aceita o termo de uso. O cadastro fica sem senha; se quiser, a pessoa define uma por "Esqueci minha senha".
- O vínculo com o Google **não é desfeito pelo próprio usuário** (nenhum registro é apagado).
- **Verificação em duas etapas:** o login com senha fica pendente até o código ser informado (até 10 minutos e 5 códigos errados; depois, novo login). São gerados 10 **códigos de recuperação** de uso único. Desativar ou gerar novos códigos exige um código atual. Quem perdeu o celular e os códigos procura o ADM, que desativa a verificação pelo painel; a pessoa ativa de novo no perfil.

### 4.3 Autocadastro e confirmação

1. Qualquer pessoa pode se autocadastrar. O cadastro fica **pendente de confirmação**.
2. **Ninguém é notificado** de novos cadastros. Existe uma lista de "cadastros pendentes" visível à equipe.
3. O usuário **não confirmado pode fazer requisições**, mas **não pode retirar equipamento nem usar o laboratório** enquanto não for confirmado.
4. Pode confirmar: qualquer professor responsável ou bolsista (de qualquer tipo, de qualquer laboratório/curso/centro). O sistema registra **quem confirmou e quando**.
5. Na prática, a confirmação acontece no fluxo: o bolsista confirma o cadastro na tela do pedido. O e-mail de resultado final ao requerente informa também a confirmação do cadastro.
6. Veracidade dos dados não é responsabilidade do bolsista nem do sistema.

### 4.4 Cadastro feito pela equipe

Professor responsável e bolsista de laboratório podem cadastrar usuários; esses cadastros já nascem confirmados (registrando quem cadastrou). A pessoa cadastrada recebe por e-mail um **link para definir a própria senha** (válido por 3 dias; depois, usa-se "Esqueci minha senha").

### 4.5 Edição

- Cada usuário edita **apenas o próprio cadastro**, exceto o **CPF**, que identifica o cadastro e só pode ser corrigido pelo ADM.
- **Somente o ADM** altera dados pessoais de outros usuários.
- Atribuir/retirar papéis não é edição de cadastro; segue a seção 5.

### 4.6 Inativação e retenção

- Usuários nunca são apagados. Inativar = deixar de aparecer em buscas e listagens.
- Após **1 ano sem atividade** (parâmetro), o usuário deixa de aparecer em buscas. Os dados permanecem.
- Se um usuário inativado se cadastrar novamente com o mesmo CPF, o **cadastro antigo é reativado**, preservando o histórico. Por segurança, a reativação **volta a exigir confirmação** pela equipe (impede que alguém que conheça o CPF assuma um cadastro antigo sem conferência).
- Dados pessoais: CPF exibido **mascarado** para todos, exceto o próprio usuário e o ADM.

### 4.7 Bloqueio

O bloqueio é **global** (vale para todos os laboratórios) e impede **qualquer nova requisição** no sistema (empréstimo ou reserva).

| Origem | Início | Fim |
|---|---|---|
| **Atraso** | Automático quando um empréstimo passa do prazo. | Automático na devolução (se não houver ocorrência). |
| **Ocorrência** (dano/falta na devolução) | Automático ao registrar a ocorrência. | Por tempo indeterminado, até ser **liberado por um professor** do laboratório da ocorrência, com **memorando explicativo obrigatório**. |

Ao ser bloqueado:
- Todas as requisições em andamento (empréstimos ainda não retirados e reservas) e **todas as reservas futuras**, inclusive recorrentes, são **canceladas**; os professores responsáveis são avisados.
- Empréstimos **já retirados continuam ativos** até a devolução.

---

## 5. Papéis e escopos

### 5.1 Princípios

- Todo cadastro é **usuário comum** por padrão, em todo o sistema.
- Uma função é uma **atribuição** (`RoleAssignment`): usuário + papel + escopo + quem atribuiu + data de início/fim. Atribuições nunca são apagadas; são encerradas (histórico preservado).
- **Fora do escopo da atribuição, a pessoa é usuário comum.** Ex.: bolsista do Lab A é comum no Lab B; o diretor de centro é comum em um laboratório onde não é professor.
- Uma pessoa pode ter **várias atribuições** (ex.: diretor de centro que também é professor responsável de um laboratório).
- Cada centro tem **no máximo um diretor ativo** e cada curso **no máximo um diretor de curso ativo**. Para trocar, encerra-se a atribuição atual e cria-se outra. Professores e bolsistas não têm limite de quantidade por escopo.
- **Atribuir um papel confirma o cadastro** do usuário, se ainda estiver pendente; quem atribuiu fica registrado como responsável pela confirmação.
- Só recebem papéis usuários ativos, em unidades (centro, curso, laboratório) ativas.
- O **ADM** é o superusuário do sistema ou quem tem a atribuição de Administrador (sem escopo).
- Os papéis se dividem em **dois domínios independentes**:
  - **Equipamentos:** professor responsável e bolsista de laboratório.
  - **Uso do espaço (Fase 2):** bolsista de centro e bolsista de curso. Estes **não têm responsabilidade sobre equipamentos**.
- Um usuário **pode aprovar a própria requisição**, desde que cada etapa seja executada por quem tem o papel da etapa (ex.: professor que requisita ainda depende do bolsista para verificar e separar).

### 5.2 Papéis

| Papel | Escopo | Atribuído por | Responsabilidades |
|---|---|---|---|
| Administrador | Global | — | Todas as permissões. Cria centros, cursos e laboratórios; nomeia diretores de centro; edita qualquer cadastro; gerencia parâmetros, calendário acadêmico e motivos padrão. |
| Diretor de centro | Centro | ADM | Atribui/retira bolsistas de centro, bolsistas de curso, diretores de curso e professores responsáveis no seu centro. Define horário de funcionamento dos laboratórios. Último substituto na cadeia (5.3). |
| Diretor de curso | Curso | Diretor de centro | Sem função própria inicialmente; **substituto do professor responsável** nos laboratórios do curso (5.3). |
| Professor responsável | Laboratório | Diretor de centro (ou ADM) | Aprova empréstimos (inclusive parcialmente) e alterações de equipamento; ajusta quantidades e prazos; inativa e dá baixa definitiva em equipamentos; libera bloqueios por ocorrência; atribui/retira bolsistas de laboratório; **tem todas as permissões do bolsista de laboratório** no seu laboratório. Fase 2: é notificado das reservas e pode cancelá-las. |
| Bolsista de laboratório | Laboratório | Professor responsável | Verifica disponibilidade; separa e disponibiliza; registra retirada e devolução (com verificação de estado); cadastra e edita equipamentos (**sujeito a aprovação**); confirma cadastros; cadastra usuários. **Não inativa equipamentos.** |
| Bolsista de centro | Centro | Diretor de centro | Fase 2: registra, recusa e cancela reservas de todos os laboratórios do centro; confirma cadastros. |
| Bolsista de curso | Curso | Diretor de centro | Fase 2: registra, recusa e cancela reservas dos laboratórios do curso; confirma cadastros. |
| Usuário comum | — | — | Edita o próprio cadastro; requisita empréstimos e reservas; consulta listas. |

### 5.3 Cadeia de substituição

Para decisões do professor responsável:

**Professor responsável → Diretor de curso → Diretor de centro**

- O diretor de curso atua quando o laboratório **não tem professor responsável** ou quando o prazo da etapa chega ao ponto de intervenção (seção 10).
- O diretor de centro atua apenas se o curso também não tiver diretor.
- Num laboratório **sem professor**, quem o substitui também assume as tarefas do bolsista de laboratório (o professor tem todas as permissões do bolsista), para que nenhum pedido fique sem responsável.

---

## 6. Matriz de permissões

Legenda: **✓** permitido · **✓ᵖ** gera alteração pendente de aprovação · **✓ˢ** como substituto (seção 5.3) · **—** não permitido.
Colunas: **Com** usuário comum · **BLab** bolsista de laboratório · **Prof** professor responsável · **DCur** diretor de curso · **BCur** bolsista de curso · **BCen** bolsista de centro · **DCen** diretor de centro · **ADM**.
Toda permissão vale **apenas no escopo** da atribuição (ADM: global).

| Ação | Com | BLab | Prof | DCur | BCur | BCen | DCen | ADM |
|---|---|---|---|---|---|---|---|---|
| **Cadastro** | | | | | | | | |
| Autocadastrar-se (sem login) | ✓ | | | | | | | |
| Editar o próprio cadastro | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Ligar conta Google institucional / ativar duas etapas no próprio cadastro | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Cadastrar usuário (já confirmado) | — | ✓ | ✓ | — | — | — | — | ✓ |
| Confirmar autocadastro | — | ✓ | ✓ | ✓ˢ | ✓ | ✓ | ✓ˢ | ✓ |
| Editar dados de outro usuário | — | — | — | — | — | — | — | ✓ |
| Inativar/reativar usuário | — | — | — | — | — | — | — | ✓ |
| Liberar bloqueio por ocorrência | — | — | ✓ | ✓ˢ | — | — | ✓ˢ | ✓ |
| **Organização** | | | | | | | | |
| Criar/editar centro, curso, laboratório | — | — | — | — | — | — | — | ✓ |
| Nomear diretor de centro | — | — | — | — | — | — | — | ✓ |
| Atribuir/retirar professor, diretor de curso, bolsista de centro e de curso | — | — | — | — | — | — | ✓ | ✓ |
| Atribuir/retirar bolsista de laboratório | — | — | ✓ | ✓ˢ | — | — | ✓ˢ | ✓ |
| Definir horário de funcionamento do laboratório | — | — | — | — | — | — | ✓ | ✓ |
| Parâmetros, calendário acadêmico, motivos padrão globais, unidades de medida, políticas de login por papel | — | — | — | — | — | — | — | ✓ |
| **Inventário** | | | | | | | | |
| Ver lista pública (nome, laboratório, disponibilidade) — inclusive sem login | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Ver detalhes: foto, descrição, conteúdo do kit, patrimônio (logado) | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Ver localização dos equipamentos (apenas do próprio laboratório) | — | ✓ | ✓ | — | — | — | — | ✓ |
| Cadastrar/editar equipamento | — | ✓ᵖ | ✓ | ✓ˢ | — | — | ✓ˢ | ✓ |
| Aprovar/recusar alteração pendente | — | — | ✓ | ✓ˢ | — | — | ✓ˢ | ✓ |
| Registrar dano/kit incompleto na devolução | — | ✓ | ✓ | — | — | — | — | ✓ |
| Registrar conserto | — | ✓ᵖ | ✓ | ✓ˢ | — | — | ✓ˢ | ✓ |
| Inativar equipamento / baixa definitiva | — | — | ✓ | ✓ˢ | — | — | ✓ˢ | ✓ |
| Requisitar transferência de equipamento para o próprio laboratório | — | — | ✓ | — | — | — | — | ✓ |
| Aprovar/recusar transferência (laboratório de origem) | — | — | ✓ | ✓ˢ | — | — | — | ✓ |
| Importar inventário por planilha | — | — | ✓ | — | — | — | — | ✓ |
| **Empréstimos** | | | | | | | | |
| Requisitar (se não bloqueado) | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Desistir do próprio pedido (até a retirada) | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Verificar disponibilidade / reprovar na verificação | — | ✓ | ✓ | — | — | — | — | ✓ |
| Aprovar, reprovar ou ajustar quantidade/prazo | — | — | ✓ | ✓ˢ | — | — | ✓ˢ | ✓ |
| Separar e disponibilizar | — | ✓ | ✓ | — | — | — | — | ✓ |
| Enviar termo de responsabilidade assinado (do próprio pedido) | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Ver termo assinado de um pedido | — | ✓ | ✓ | — | — | — | — | ✓ |
| Registrar retirada (exige termo assinado) e devolução | — | ✓ | ✓ | — | — | — | — | ✓ |
| Definir prazo de devolução acima do máximo | — | — | ✓ | ✓ˢ | — | — | ✓ˢ | ✓ |
| **Reservas (Fase 2)** | | | | | | | | |
| Requisitar reserva (se não bloqueado) | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Registrar ou recusar reserva | — | — | — | — | ✓ | ✓ | — | ✓ |
| Cancelar a própria reserva | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Cancelar reserva de outra pessoa (com justificativa) | — | — | ✓ | ✓ˢ | ✓ | ✓ | ✓ˢ | ✓ |
| Confirmar reserva antes do fim da janela | — | — | ✓ | ✓ˢ | — | — | ✓ˢ | ✓ |
| **Consulta** | | | | | | | | |
| Relatórios | — | ✓ (lab) | ✓ (lab) | ✓ (curso) | — | — | ✓ (centro) | ✓ |
| Auditoria | — | — | ✓ (lab) | ✓ (curso) | — | — | ✓ (centro) | ✓ |

> O requerente **pode cancelar** a própria reserva (Fase 2); o professor responsável do laboratório é notificado (seção 16.1).

---

## 7. Inventário

### 7.1 Categorias

A categoria define o **comportamento** do item. Novas categorias podem ser criadas pelo ADM, sempre associadas a um dos comportamentos:

| Comportamento | Exemplos | Controle |
|---|---|---|
| **Durável** (`DURABLE`) | Osciloscópio, multímetro, fonte | Por quantidade, retorno obrigatório. Dano registrado como quantidade ("z unidades danificadas"), sem identificar a unidade. |
| **Kit** (`KIT`) | Kit de protoboard com componentes | O kit conta como uma unidade. Na devolução: *completo* ou *incompleto* + descrição do que falta. Kit incompleto continua emprestável e aparece no relatório de reposição. |
| **Consumível** (`CONSUMABLE`) | LEDs, resistores, jumpers, reagentes, fio de cobre | Sai do estoque sem retorno. Controle de saldo e alerta de estoque mínimo. Pode usar qualquer unidade de medida (7.3). |

### 7.2 Dados do equipamento

Laboratório, código (único), nome, categoria, unidade de medida, descrição, conteúdo do kit (se kit), patrimônio(s) (texto livre, opcional), localização, foto, estoque mínimo (consumíveis), data da última verificação, ativo/inativo.

### 7.3 Quantidades

As quantidades **nunca são digitadas**: são derivadas do livro de movimentações.

```
disponível = total − danificada − emprestada − comprometida
```

**Unidade de medida**

- Cada equipamento tem uma **unidade de medida fixa**, escolhida no cadastro, a partir de uma lista mantida pelo ADM (ex.: unidade, par, caixa, L, mL, kg, g, m, cm).
- **Todas as quantidades do equipamento** (total, disponível, comprometida, emprestada, estoque mínimo, movimentações, itens de pedido) são registradas **nessa mesma unidade**. Assim a comparação com o estoque mínimo é sempre entre números da mesma unidade, e o alerta funciona para qualquer item.
- Duráveis e kits usam sempre **unidade** e quantidades inteiras (dano e kit incompleto são contados por unidade).
- Consumíveis podem usar qualquer unidade e aceitam **quantidades decimais** (ex.: 0,25 L), com a precisão definida pela unidade.
- A unidade não pode ser alterada depois que o equipamento tiver movimentações (evita reinterpretar o histórico). Para mudar, cadastra-se um novo equipamento e transfere-se o saldo por ajuste.
- Conversão automática entre unidades (ex.: pedir em mL um item cadastrado em L) **não** faz parte do escopo atual; pode ser adicionada depois, pois cada unidade terá sua grandeza (volume, massa, comprimento, contagem).

- **Comprometida:** reservada na verificação do bolsista, aguardando aprovação/retirada.
- **Emprestada:** retirada pelo requerente.
- **Danificada:** registrada na devolução; volta a disponível por conserto; sai do total por baixa definitiva.
- **Kits incompletos** são contados à parte, apenas para informação (não reduzem a disponibilidade).

### 7.4 Livro de movimentações

Todo evento de estoque gera um registro imutável com tipo, quantidade, usuário, data/hora, referência (ex.: pedido) e observação.

Tipos: entrada (aquisição/importação), comprometimento, liberação, retirada, devolução, dano, conserto, baixa definitiva, consumo, ajuste, transferência (saída/entrada), kit incompleto, kit recomposto.

### 7.5 Alterações pendentes

- Cadastro, edição, ajuste de quantidade e registro de conserto feitos pelo **bolsista de laboratório** geram uma **alteração pendente**, sem efeito até a aprovação.
- O professor responsável aprova ou recusa (com motivo). Alterações feitas pelo professor têm efeito imediato (auditadas).
- Prazos: lembretes em 48h e 72h; a partir de 72h o diretor de curso pode aprovar. **Não há cancelamento automático.**
- Se o equipamento tiver empréstimo em andamento, o professor é alertado na tela de aprovação.
- Tipos de alteração pendente: **cadastro**, **edição de dados** e **movimentação de estoque** (entrada, ajuste, conserto, kit recomposto). Na edição, o professor vê apenas o que muda (valor atual → proposto). Ao aprovar, a movimentação é registrada em nome de quem propôs.
- O **código** do equipamento é único em todo o sistema.

### 7.6 Outras regras

- **Inativação e baixa definitiva:** apenas professor (ou substituto) e ADM. O bolsista registra dano na devolução, sempre com aviso aos professores. Um equipamento com quantidade emprestada ou comprometida não pode ser inativado. A baixa definitiva retira do total unidades **danificadas**; perdas de unidades disponíveis são registradas como ajuste (redução), com motivo.
- **Transferência** entre laboratórios: ver 7.7.
- **Importação por planilha** (Excel/CSV) por laboratório, com pré-visualização e validação antes de gravar. Todos os erros são listados por linha; se houver qualquer erro, nada é importado (tudo ou nada). Há um modelo de planilha para baixar. Limite de 2.000 linhas por arquivo.
- **Alerta de estoque mínimo** de consumíveis para o professor e os bolsistas do laboratório, quando o disponível fica **igual ou abaixo** do mínimo, ambos na unidade do equipamento (ex.: "Álcool 70% — disponível 0,8 L, mínimo 1 L").
- **Vistoria contínua:** cada verificação de disponibilidade atualiza a data de última verificação; relatório de equipamentos sem verificação há mais de N dias (parâmetro).
- **Visibilidade:** a lista pública mostra nome, laboratório, categoria e disponibilidade, e pode ser filtrada por laboratório. Foto, descrição, conteúdo do kit e patrimônio aparecem só com login. A **localização** (onde o equipamento é guardado) é visível **apenas aos professores responsáveis e bolsistas do laboratório** a que o equipamento pertence (e ao ADM).

### 7.7 Transferência entre laboratórios

Transferência **permanente** de quantidade de um equipamento de um laboratório para outro. Uso temporário não é transferência: o professor faz um empréstimo comum.

1. **Somente professores responsáveis** podem requisitar, e apenas **para o seu próprio laboratório** (laboratório de destino), informando equipamento, quantidade e justificativa.
   - Origem e destino devem pertencer ao **mesmo centro**. Transferências entre centros diferentes podem ser habilitadas no futuro.
2. O **professor responsável do laboratório de origem** aprova (total ou parcialmente) ou recusa, com justificativa. Na ausência de professor, atua o diretor de curso do laboratório de origem. O diretor de centro **não** participa da transferência, nem como substituto.
3. Só pode ser transferida quantidade **disponível** (não emprestada, comprometida ou danificada).
4. **Na requisição**, o professor de destino indica se a quantidade entra em um equipamento já cadastrado no seu laboratório (mesma unidade e mesmo tipo) ou se, na aprovação, será criado um novo cadastro com os dados copiados do original (código: código de origem + identificador do laboratório de destino).
5. A transferência gera duas movimentações vinculadas: **saída** na origem e **entrada** no destino.
6. Os bolsistas dos dois laboratórios são notificados para a entrega física.
7. Prazos: lembretes em 48h e 72h ao professor de origem (diretor de curso notificado em 72h, podendo intervir); expira em 120h, como na seção 10.1.

---

## 8. Empréstimos

### 8.1 Estrutura

```
Requisição (LoanRequest)            ← o "carrinho" do usuário
 ├── Pedido do Lab A (LabLoan)      ← fluxo, responsáveis e datas próprios
 │    ├── Item: Multímetro × 5
 │    └── Item: Fonte × 2
 └── Pedido do Lab B (LabLoan)
      └── Item: Kit protoboard × 3
```

- Uma requisição pode ter **vários tipos e quantidades** de equipamento, de **vários laboratórios**.
- Cada pedido por laboratório segue **seu próprio fluxo**, de forma independente: aprovação, e-mail de resultado, retirada e devolução.
- **Tipo de uso** (informativo, para controle e relatórios; não altera regras): *uso em sala de aula* ou *empréstimo externo*.
- **Datas:** requisição, retirada e devolução, sempre **efetivas** (registradas no momento do ato), além do **prazo de devolução**.
- **Data de devolução:** informada pelo requerente **no ato da requisição**, limitada ao máximo padrão de **30 dias corridos**. Se for necessário mais tempo, o requerente indica isso na requisição e **o professor ajusta** a data na aprovação; só o professor pode definir prazo maior que o máximo.
- **Termo de responsabilidade assinado:** requisito obrigatório para a retirada (seção 8.4).

### 8.2 Estados do pedido por laboratório

```mermaid
stateDiagram-v2
    [*] --> REQUESTED: usuário requisita
    REQUESTED --> VERIFIED: bolsista verifica (estoque comprometido)
    VERIFIED --> APPROVED: professor aprova (total ou parcial)
    APPROVED --> READY_FOR_PICKUP: bolsista separa (exige cadastro confirmado)
    READY_FOR_PICKUP --> CHECKED_OUT: bolsista registra retirada (exige termo assinado)
    CHECKED_OUT --> RETURNED: bolsista registra devolução
    REQUESTED --> REJECTED
    VERIFIED --> REJECTED
    APPROVED --> REJECTED
    REQUESTED --> EXPIRED: prazo esgotado
    VERIFIED --> EXPIRED: prazo esgotado
    REQUESTED --> CANCELED: usuário bloqueado
    VERIFIED --> CANCELED: usuário bloqueado
    APPROVED --> CANCELED: usuário bloqueado
    READY_FOR_PICKUP --> CANCELED: usuário bloqueado
    REQUESTED --> CANCELED: requerente desiste
    VERIFIED --> CANCELED: requerente desiste
    APPROVED --> CANCELED: requerente desiste
    READY_FOR_PICKUP --> CANCELED: requerente desiste
    READY_FOR_PICKUP --> EXPIRED: não retirado no prazo
    RETURNED --> [*]
    REJECTED --> [*]
    EXPIRED --> [*]
    CANCELED --> [*]
```

| Estado | Interface | Quem age | Efeito no estoque |
|---|---|---|---|
| `REQUESTED` | Solicitado | Bolsista de laboratório | — |
| `VERIFIED` | Disponibilidade verificada | Professor | Quantidade **comprometida** |
| `APPROVED` | Aprovado | Bolsista de laboratório | Ajusta o comprometido à quantidade aprovada |
| `READY_FOR_PICKUP` | Pronto para retirada | Requerente (envia o termo) e bolsista de laboratório | — |
| `CHECKED_OUT` | Emprestado | Bolsista de laboratório | Comprometido → emprestado |
| `RETURNED` | Devolvido | — | Emprestado → disponível (ou danificado) |
| `REJECTED` | Reprovado | — | Libera o comprometido |
| `EXPIRED` | Expirado | — | Libera o comprometido |
| `CANCELED` | Cancelado | — | Libera o comprometido |

**Em atraso** não é um estado: é uma condição calculada (`CHECKED_OUT` com prazo vencido), exibida em destaque e usada para bloqueio e lembretes.

### 8.3 Regras do fluxo

1. **Quem age primeiro assume a etapa.** O sistema registra quem executou cada transição, quando e com qual justificativa (`LoanTransition`). As transições usam trava no banco para impedir que duas pessoas processem a mesma etapa ao mesmo tempo.
2. **Verificação:** o bolsista confirma que há disponibilidade; a quantidade é comprometida nesse momento. A disponibilidade exibida na requisição é apenas indicativa.
3. **Aprovação parcial:** o professor pode reduzir quantidades ou ajustar o prazo; a **justificativa é obrigatória** e aparece no e-mail ao requerente.
4. **Desistência:** o requerente pode desistir do próprio pedido a qualquer momento **até a retirada**. O estoque comprometido é liberado e os bolsistas do laboratório são avisados.
5. **Reprovação:** possível em qualquer etapa até a aprovação (`REQUESTED`, `VERIFIED`, `APPROVED`), sempre com justificativa (motivo padrão editável). Os professores são **sempre avisados** com a descrição do ocorrido.
6. **Separação** só é permitida se o cadastro do requerente estiver confirmado; o bolsista pode confirmá-lo na mesma tela.
7. **Retirada:** só pode ser registrada depois que o requerente enviar o **termo de responsabilidade assinado** (seção 8.4). O termo assinado substitui o comprovante impresso.
   Se o pedido não for retirado em **5 dias corridos** após ficar pronto, ele **expira** automaticamente: o estoque é liberado e o requerente e os bolsistas são avisados.
8. **Devolução:** todos os itens do pedido voltam **no mesmo momento** (sem devolução parcial). O bolsista registra o estado: quantidade danificada por item; para kits, completo/incompleto com descrição.
9. **Consumíveis** não entram na devolução; saem do estoque na retirada.

### 8.3.1 Detalhes de implementação (etapa 5)

- A requisição é montada num **carrinho**; ela pode pedir mais do que o disponível no momento (a tela avisa), pois quem confere é o bolsista.
- Na **verificação**, se não houver quantidade suficiente, o sistema recusa comprometer o estoque e o bolsista reprova o pedido com o motivo.
- O professor não aprova "zero itens": para recusar tudo, usa "Reprovar". Ampliar o prazo além de 30 dias também exige justificativa.
- Na **devolução**, unidades **não devolvidas** saem do total (ajuste de redução com referência ao pedido). Kit incompleto também é ocorrência e gera bloqueio.
- O **atraso** bloqueia novas requisições a partir do dia seguinte ao prazo, mesmo antes da rotina automática registrar o bloqueio; a rotina registra o bloqueio e cancela os pedidos em andamento do usuário. A devolução libera o bloqueio por atraso automaticamente.
- As rotinas de **expiração** (análise parada por 120h; pedido pronto não retirado em 5 dias) e de **registro de atrasos** existem como serviços; o agendamento periódico e os e-mails entram na etapa de notificações.

### 8.4 Termo de responsabilidade

1. **Geração:** o sistema gera o termo em PDF para **cada pedido por laboratório**, assim que o professor aprova o pedido (quando itens, quantidades e data de devolução estão definidos). O termo contém:
   - nome do laboratório (e curso/centro);
   - dados do requerente (nome completo e CPF);
   - lista dos itens emprestados **daquele laboratório** (apenas), com descrição, quantidade e unidade de medida;
   - data de devolução;
   - tipo de uso;
   - texto de responsabilidade (definido pelo ADM);
   - **código do termo**, que identifica o pedido.

   Uma requisição com itens de vários laboratórios gera **um termo por laboratório**, cada um com seu próprio código.

2. **Assinatura:** o requerente baixa o termo, assina digitalmente (ex.: assinatura eletrônica gov.br) e **envia o PDF assinado** pelo sistema.
3. **Momento:** o termo fica disponível na página do pedido e segue no e-mail de "pronto para retirada". O envio pode ser feito **a qualquer momento** a partir da aprovação, mas a **retirada só é liberada após o envio**. A liberação é **independente por laboratório**: enviar o termo do Lab A libera apenas a retirada no Lab A; os itens do Lab B continuam aguardando o termo do Lab B.
4. **Validação automática:** o sistema aceita apenas PDF, dentro do tamanho máximo (parâmetro), que contenha assinatura digital e o **código do termo** correspondente ao pedido (o código fica no texto e nos metadados do PDF). A conferência da validade da assinatura pode ser feita pelo bolsista no validador oficial do governo; a validação criptográfica automática fica para evolução futura.
5. **Reenvio:** enquanto a retirada não for registrada, o requerente pode substituir o arquivo; todas as versões ficam guardadas.
6. **Aviso:** os bolsistas do laboratório são notificados quando o termo assinado é enviado.
7. **Guarda e acesso:** os arquivos nunca são apagados e ficam em armazenamento privado. Só acessam o requerente, os professores e bolsistas do laboratório e o ADM, sempre por meio do sistema (com verificação de permissão), nunca por link público.

### 8.5 Ocorrências

- Dano ou falta registrados na devolução geram uma **ocorrência** vinculada ao usuário e ao pedido.
- Os professores do laboratório são avisados.
- O usuário é **bloqueado por tempo indeterminado** até a liberação por um professor do laboratório (ou substituto), com memorando obrigatório (seção 4.7).

---

## 9. Motivos padrão

- Catálogo de justificativas (ex.: "Equipamento indisponível", "Quantidade insuficiente", "Equipamento em manutenção", "Prazo de análise expirado").
- Catálogo global gerenciado pelo ADM, que também pode cadastrar motivos próprios de um laboratório. Nos formulários, o motivo é escolhido numa lista e o texto continua editável.
- Quem justifica escolhe um motivo e **pode editar o texto** na hora. O sistema grava o **texto final enviado**; mudanças posteriores no catálogo não alteram o histórico.
- Usado em: reprovações, cancelamentos, ajustes de quantidade/prazo, recusa de alterações pendentes e cancelamento de reservas. A liberação de bloqueio usa memorando livre.

---

## 10. Prazos e automações

Todos os prazos contam **horas/dias corridos** e são configuráveis (seção 14).

### 10.1 Etapas do empréstimo

| Etapa | 0h | 48h | 72h | 120h |
|---|---|---|---|---|
| Verificação (`REQUESTED`) | Notifica os bolsistas do laboratório | Lembrete aos bolsistas | Novo lembrete + professores notificados, podendo intervir | Expira |
| Aprovação (`VERIFIED`) | Notifica os professores | Lembrete aos professores | Novo lembrete + diretor de curso notificado, podendo intervir | Expira |

- Expiração: motivo padrão "Prazo de análise expirado"; requerente avisado; estoque comprometido **liberado**.
- Pior caso para o requerente: cerca de 10 dias até o cancelamento.
- Pedido pronto e não retirado: expira após **5 dias corridos** em `READY_FOR_PICKUP`, com estoque liberado e aviso ao requerente e aos bolsistas.

### 10.2 Atraso na devolução

- Lembrete ao requerente **2 dias antes** do prazo.
- No dia do atraso: aviso ao requerente e aos bolsistas do laboratório; o usuário é **bloqueado**.
- Novo aviso a cada **3 dias** enquanto durar o atraso.

### 10.3 Execução

As automações rodam em uma **tarefa periódica** (`python manage.py run_scheduled_tasks`, idempotente). No Docker Compose, o serviço `scheduler` a executa a cada 5 minutos; em outra hospedagem, pode ser agendada por cron. Ela expira pedidos e transferências parados, registra bloqueios por atraso, envia os lembretes e reenvia e-mails que falharam.

---

## 11. Notificações

### 11.1 Eventos do empréstimo

| Evento | Destinatários | Conteúdo |
|---|---|---|
| Requisição criada | Bolsistas do laboratório | Itens, quantidades, requerente, data de devolução informada |
| Disponibilidade verificada | Professores do laboratório | Itens, parecer do bolsista |
| Decisão do professor | Bolsistas do laboratório | Aprovação (com ajustes) ou reprovação |
| Pronto para retirada | **Requerente** (resultado final) | Itens e quantidades aprovados, justificativa de ajustes, laboratório de retirada (sem a localização interna dos equipamentos), prazo; **termo de responsabilidade para assinatura**, com a instrução de que a retirada depende do envio do termo assinado; confirmação do cadastro, se feita agora |
| Termo assinado enviado | Bolsistas do laboratório | Pedido e código do termo |
| Reprovação (qualquer etapa) | Requerente, bolsistas e professores do laboratório | Justificativa |
| Expiração por prazo (análise ou não retirada) | Requerente, bolsistas e professores | Motivo padrão |
| Desistência do requerente | Bolsistas do laboratório | Pedido cancelado; estoque liberado |
| Lembretes de etapa | Conforme seção 10.1 | Pendência e tempo decorrido |
| Devolução com ocorrência | Professores do laboratório | Descrição do dano/falta |
| Atraso | Requerente e bolsistas | Prazo vencido, bloqueio |
| Bloqueio com cancelamentos | Professores dos laboratórios afetados | Requisições e reservas canceladas |
| Alteração de equipamento pendente | Professores do laboratório | Alteração proposta |
| Transferência requisitada | Professores do laboratório de origem | Equipamento, quantidade, justificativa, laboratório de destino |
| Transferência decidida | Professor requisitante; bolsistas dos dois laboratórios (se aprovada) | Decisão, quantidade e justificativa |

O requerente **não** é notificado a cada etapa; apenas do **resultado final** (e de reprovação, expiração, cancelamento e atraso).

### 11.1.1 Destinatários na prática (etapa 6)

- "Bolsistas do laboratório": se o laboratório não tiver bolsista, o aviso vai para quem decide por ele (professor ou substituto). "Professores": sem professor, vai para o diretor de curso e, sem ele, para o diretor de centro — exceto nas transferências, em que o diretor de centro não participa.
- **Estoque mínimo:** o aviso é enviado quando o disponível **cruza** o mínimo, uma vez, e não a cada movimentação abaixo dele.
- **Transferência aprovada:** além do requerente, as equipes dos dois laboratórios são avisadas para combinar a entrega física.
- **Lembretes:** 48h para quem responde pela etapa; 72h com o substituto (verificação: professor; aprovação e alterações de equipamento: diretor de curso). Cada lembrete é enviado uma única vez por etapa.

### 11.2 Arquitetura

- As regras disparam **eventos**; uma camada separada decide canais e destinatários. Canal atual: **e-mail**. Preparada para WhatsApp e envio assíncrono.
- E-mails em português, com templates próprios (texto e HTML).
- **Registro de envios:** data, destinatário, evento e status; permite reenviar falhas.
- Em desenvolvimento, os e-mails são capturados localmente (Mailpit), sem envio real.
- Os eventos são processados **depois** que a operação é gravada no banco, para nunca avisar algo que foi desfeito. Um e-mail por destinatário (ninguém vê o endereço dos outros); falhas são reenviadas automaticamente até 5 tentativas, e o ADM pode reenviar pelo painel.
- Os links dos e-mails usam o endereço público do sistema (`SITE_URL`).

---

## 12. Auditoria

- Registro **imutável** de toda criação, alteração, inativação, transição de estado e atribuição/retirada de papel: quem, quando, o quê, valores anteriores e novos.
- Acesso: ADM (tudo), diretor de centro (seu centro), diretor de curso (seu curso), professor (seu laboratório).
- O livro de movimentações (7.4) e o histórico de transições (8.3) complementam a auditoria.
- A auditoria registra **quem** alterou (ou "sistema", nas rotinas automáticas), **quando** e os **valores anteriores e novos** de cada campo; senhas nunca são registradas. Cadastros de usuários (sem escopo) são vistos apenas pelo ADM.

---

## 13. Relatórios

Para auditoria da universidade e inventário, filtráveis por laboratório, curso, centro e período, com exportação (CSV) e versão para impressão:

1. Inventário por laboratório (total, disponível, danificado, emprestado).
2. Movimentações de estoque por período.
3. Empréstimos por período, status e tipo de uso.
4. Equipamentos mais requisitados.
5. Empréstimos em atraso e ocorrências.
6. Usuários bloqueados.
7. Itens danificados, kits incompletos e consumíveis abaixo do mínimo.
8. Equipamentos sem verificação há mais de N dias.
9. Histórico de um usuário.
10. Trilha de auditoria.

---

## 14. Parâmetros configuráveis

Editáveis pelo ADM, sem alterar código. Valores iniciais:

| Parâmetro | Padrão | Observação |
|---|---|---|
| Prazo máximo de empréstimo | 30 dias corridos | Professor pode exceder |
| Lembrete de etapa | 48h | Seção 10.1 |
| Segundo lembrete + intervenção | 72h | Seção 10.1 |
| Expiração da etapa | 120h | Seção 10.1 |
| Lembrete antes do vencimento | 2 dias | |
| Repetição do aviso de atraso | a cada 3 dias | |
| Ocultar usuário inativo das buscas | 365 dias | Dados nunca são apagados |
| Alerta de equipamento sem verificação | 180 dias | |
| Tentativas de login antes de bloqueio temporário | 5 em 15 min por identificação; 20 em 15 min por IP | |
| Tamanho máximo do termo assinado (PDF) | 10 MB | |
| Domínio aceito no login com Google | `uemasul.edu.br` | Seção 4.2 |
| Políticas de login por papel (Google obrigatório / duas etapas obrigatória) | Todas desativadas | Seção 4.2 |
| Texto do termo de responsabilidade | Definido pelo ADM | Seção 8.4 |
| Pedido pronto não retirado | 5 dias corridos | Expira e libera o estoque |
| *Fase 2:* antecedência mínima da reserva | 72h | |
| *Fase 2:* janela do professor | 72h após o registro | Limitada ao início da reserva |
| *Fase 2:* horário de funcionamento padrão | Seg–sex 8h–22h · Sáb 8h–18h · Dom fechado | Sobrescrevível por laboratório |

---

## 15. Requisitos não funcionais

**Segurança**
- Toda view verifica permissão **por objeto e por escopo** (impede acessar recursos de outro laboratório trocando o ID na URL).
- Regras de permissão centralizadas em uma camada de políticas, cobertas por testes da matriz da seção 6.
- HTTPS, cookies seguros e cabeçalhos de segurança em produção; limite de tentativas de login; política de senha; recuperação por e-mail.
- Login com Google institucional (OpenID Connect) e verificação em duas etapas por aplicativo autenticador, com políticas por papel (seção 4.2).
- **Requisito para a TI:** cliente OAuth no Google Cloud da universidade para o login com Google (pode ser solicitado junto com a conta de serviço do calendário da Fase 2).
- Segredos apenas em variáveis de ambiente.

**LGPD**
- CPF mascarado na interface (exceto para o próprio usuário e o ADM).
- O calendário público (Fase 2) não exibe dados pessoais.
- Termo de uso no autocadastro.
- Termos de responsabilidade assinados em armazenamento privado, acessíveis apenas por meio do sistema, com verificação de permissão (seção 8.4).
- Política de nunca excluir dados: a base legal (auditoria e prestação de contas da administração pública) deve ser validada com o encarregado de dados da UEMASUL.

**Proteções adicionais (etapa de segurança e desempenho)**
- Política de Segurança de Conteúdo (CSP): só scripts servidos pelo próprio sistema; nenhum JavaScript embutido no HTML. Bootstrap servido localmente, sem CDN.
- Limite geral de requisições por usuário ou IP (padrão: 120 por minuto) e limites específicos para autocadastro, recuperação de senha, carrinho, envio de termo e importação; ao exceder, página de aviso (429).
- Fotos: JPG, PNG ou WebP, até 5 MB, conteúdo conferido como imagem. Planilhas: até 5 MB, com proteção contra arquivos compactados que "explodem" ao abrir.
- Formulários são enviados uma única vez (clique duplo não repete a ação).
- Barreira principal contra abuso no servidor web da hospedagem (Nginx), conforme `docs/desempenho-e-seguranca.md`.

**Desempenho (meta: 100 usuários simultâneos num servidor de 2 vCPUs e 2 GB)**
- Papéis do usuário lidos uma vez por requisição; telas sem consultas que crescem com o volume de dados (coberto por testes).
- Busca de equipamentos sem acentos e sem diferenciar maiúsculas, com índice (extensão pg_trgm do PostgreSQL).
- E-mails enviados em segundo plano pela rotina automática, a cada minuto: a tela não espera o servidor de e-mail.
- Pool de conexões com o banco, Gunicorn com processos e threads, cache de 60 segundos da lista pública para visitantes sem login.

**Integridade**
- PostgreSQL em todos os ambientes (inclusive desenvolvimento, via Docker).
- Transições de estado e movimentações de estoque em transações atômicas com trava de linha.
- Chaves estrangeiras protegidas contra exclusão em cascata (`PROTECT`); inativação lógica em vez de exclusão.

**Operação**
- Configuração por variáveis de ambiente; configurações separadas por ambiente (desenvolvimento, testes, produção).
- Docker Compose para desenvolvimento (aplicação, PostgreSQL, Mailpit), portável para a hospedagem.
- Fuso horário `America/Fortaleza`; idioma `pt-br`.
- Testes automatizados (pytest) cobrindo a matriz de permissões, as máquinas de estado e o estoque.
- Layout atual (Bootstrap 5) preservado.

---

## 16. Fase 2 — Calendário de uso dos laboratórios

*Especificação para implementação posterior. A Fase 1 deve ser construída de forma compatível (fluxo de aprovação reaproveitável, notificações desacopladas, PostgreSQL).*

### 16.1 Regras gerais

- Qualquer usuário não bloqueado pode requisitar o uso de um laboratório, informando **data, horário, descrição do uso** e se o uso é **exclusivo** ou **compartilhado**.
- A reserva é sempre do **laboratório inteiro**.
- **Antecedência mínima:** 72h (parâmetro).
- **Sem limite de duração** nem blocos fixos de horário; casos especiais ficam a critério do professor.
- Reservas só são aceitas em **dias válidos** do calendário acadêmico e dentro do **horário de funcionamento** do laboratório.
- O **requerente pode cancelar** a própria reserva, em qualquer estado ainda não encerrado, informando o motivo (opcional). O **professor responsável** do laboratório é notificado do cancelamento, e o evento é removido do calendário público. Em uma série recorrente, o requerente pode cancelar uma ocorrência ou a série inteira.
- Usuário não confirmado pode requisitar, mas não usa o laboratório sem confirmação; o bolsista confirma o cadastro ao registrar.

### 16.2 Fluxo e estados

```mermaid
stateDiagram-v2
    [*] --> REQUESTED: usuário requisita (≥ 72h antes)
    REQUESTED --> UNDER_REVIEW: bolsista de curso/centro registra
    REQUESTED --> REJECTED: bolsista recusa
    REQUESTED --> EXPIRED: não processada até o início
    UNDER_REVIEW --> CONFIRMED: fim da janela sem manifestação ou confirmação do professor
    REQUESTED --> CANCELED: requerente cancela
    UNDER_REVIEW --> CANCELED: professor cancela (justificativa)
    UNDER_REVIEW --> CANCELED: requerente cancela
    CONFIRMED --> CANCELED: professor ou bolsista cancela (justificativa)
    CONFIRMED --> CANCELED: requerente cancela
    REQUESTED --> CANCELED: usuário bloqueado
    UNDER_REVIEW --> CANCELED: usuário bloqueado
    CONFIRMED --> CANCELED: usuário bloqueado
    CONFIRMED --> [*]
    REJECTED --> [*]
    EXPIRED --> [*]
    CANCELED --> [*]
```

1. O usuário requisita. São notificados os **bolsistas do curso** do laboratório e os **bolsistas de centro**; quem agir primeiro assume.
2. O bolsista **registra** (ou recusa). A reserva entra em análise, é publicada no calendário como **"[Em análise]"** e os **professores responsáveis** são notificados (sem professor: diretor de curso; sem diretor de curso: diretor de centro).
3. **Janela do professor:** termina no que ocorrer primeiro, **72h após o registro** ou o **início da reserva**. Nesse período, o professor pode cancelar com justificativa ou confirmar antecipadamente.
4. Sem manifestação, a reserva é **confirmada automaticamente**. O requerente recebe o resultado final.
5. Mesmo confirmada, a reserva pode ser **cancelada** pelo professor ou por um bolsista (de curso ou de centro), com justificativa e aviso ao requerente.

### 16.3 Exclusividade

| Nova reserva | Coincide com compartilhada | Coincide com exclusiva |
|---|---|---|
| Compartilhada | Permitido | Bloqueado |
| Exclusiva | Bloqueado | Bloqueado |

- Conflitos são exibidos ao bolsista; o sistema **nunca derruba** uma reserva existente.
- Reserva exclusiva notifica os professores responsáveis.

### 16.4 Reservas recorrentes

- Limitadas ao período letivo; datas em feriados e dias fechados são **puladas automaticamente**.
- Datas com conflito são exibidas; o bolsista registra a série **sem essas datas** ou recusa a série.
- A série é registrada e analisada **de uma vez**; uma ocorrência isolada pode ser cancelada.

### 16.5 Calendário acadêmico e horários

- O ADM cadastra o calendário acadêmico no início do ano e o altera quando necessário: dias letivos, feriados, sábados letivos e exceções (abertura ou fechamento especial).
- Horário de funcionamento: padrão global definido pelo ADM (seg–sex 8h–22h, sáb 8h–18h, dom fechado); o ADM ou o diretor de centro pode definir horário próprio por laboratório.
- Se uma alteração no calendário ou no horário invalidar reservas confirmadas, elas são **sinalizadas** para o bolsista decidir e o professor é avisado. Não há cancelamento automático.

### 16.6 Integração com o Google Calendar (Google Workspace)

- **O sistema é a fonte oficial.** Reservas nunca são criadas ou alteradas pelo Google.
- Cada laboratório tem um **calendário Google próprio**, público e somente leitura. Cada pessoa adiciona ao seu calendário pessoal os laboratórios que usa.
- O sistema cria, altera e remove eventos via API (conta de serviço do Workspace), logo após cada transição.
- Padrão visual: **cinza "[Em análise]"**, **amarelo** uso compartilhado, **vermelho** uso exclusivo. Horário livre = sem evento. Se a cor não for visível para quem assina, usa-se prefixo no título (ex.: "[EXCLUSIVO]").
- O evento público mostra **horário e finalidade** (ex.: "Aula prática — Física Experimental I"), **sem dados pessoais**.
- O requerente é adicionado como **convidado** do evento, para que a reserva apareça no seu calendário pessoal.
- Cancelamento **remove** o evento do calendário público; o registro permanece no sistema.
- Falhas de sincronização entram em fila de nova tentativa; a reserva vale no sistema independentemente do Google.
- **Requisito para a TI:** conta de serviço no Google Workspace com permissão de edição nos calendários dos laboratórios.

---

## 17. Modelo de dados (Fase 1)

Visão simplificada das entidades principais. Campos de auditoria (`created_at`, `created_by`, `is_active` etc.) omitidos.

```mermaid
erDiagram
    User ||--|| Profile : "tem"
    User ||--o{ RoleAssignment : "recebe"
    Center ||--o{ Course : "agrupa"
    Course ||--o{ Laboratory : "agrupa"
    RoleAssignment }o--o| Center : "escopo"
    RoleAssignment }o--o| Course : "escopo"
    RoleAssignment }o--o| Laboratory : "escopo"
    Laboratory ||--o{ Equipment : "possui"
    EquipmentCategory ||--o{ Equipment : "classifica"
    UnitOfMeasure ||--o{ Equipment : "mede"
    Equipment ||--o{ StockMovement : "movimenta"
    Equipment ||--o{ EquipmentChangeRequest : "alteração pendente"
    User ||--o{ LoanRequest : "requisita"
    LoanRequest ||--|{ LabLoan : "divide por laboratório"
    Laboratory ||--o{ LabLoan : "processa"
    LabLoan ||--|{ LoanItem : "contém"
    Equipment ||--o{ LoanItem : "é pedido em"
    LabLoan ||--o{ LoanTransition : "histórico"
    LabLoan ||--o{ Occurrence : "gera"
    LabLoan ||--o{ SignedTerm : "recebe termo assinado"
    User ||--o{ UserBlock : "sofre"
    Occurrence |o--o| UserBlock : "origina"

    User {
        string full_name
        string cpf UK
        string email UK
        string phone
        string nickname
        bool is_confirmed
    }
    RoleAssignment {
        enum role
        datetime starts_at
        datetime ends_at
    }
    Equipment {
        string code UK
        string name
        decimal min_stock
        datetime last_verified_at
    }
    EquipmentCategory {
        string name
        enum behavior "DURABLE | KIT | CONSUMABLE"
    }
    StockMovement {
        enum kind
        decimal quantity
    }
    LoanRequest {
        enum usage_type "CLASSROOM | EXTERNAL"
        date proposed_due_date
    }
    LabLoan {
        enum status
        date due_date
        string term_code UK
        datetime picked_up_at
        datetime returned_at
    }
    LoanItem {
        decimal requested_quantity
        decimal approved_quantity
        int damaged_quantity
        bool kit_incomplete
    }
    LoanTransition {
        enum from_status
        enum to_status
        text justification
    }
    UserBlock {
        enum origin "OVERDUE | OCCURRENCE"
        datetime released_at
        text release_memo
    }
```

Entidades de apoio: contas Google vinculadas e dispositivos de verificação em duas etapas (gerenciados pela biblioteca de autenticação), `LoginPolicy` (políticas por papel), `SignedTerm` (arquivo, data de envio, versão), `TransferRequest`, `SystemSetting`, `ReasonTemplate`, `OutboundMessage` (registro de envios), `AuditLog`.
Fase 2 acrescenta: `AcademicCalendarDay`, `OpeningHours`, `BookingSeries`, `Booking`, `BookingTransition`, `CalendarSyncTask`.

---

## 18. Estrutura do código

```
config/                 settings (base, dev, test, prod), urls, wsgi/asgi
apps/
  core/                 parâmetros, motivos padrão, utilidades, políticas de permissão
  accounts/             User, Profile, autenticação (e-mail/CPF), confirmação
  organization/         Center, Course, Laboratory, RoleAssignment
  inventory/            EquipmentCategory, Equipment, StockMovement, EquipmentChangeRequest
  loans/                LoanRequest, LabLoan, LoanItem, LoanTransition, Occurrence, UserBlock
  notifications/        eventos, canais, templates de e-mail, OutboundMessage
  audit/                AuditLog
  reports/              relatórios e exportações
  scheduling/           (Fase 2) calendário acadêmico, reservas, sincronização Google
templates/              layout base (Bootstrap 5), includes, páginas de erro
docs/                   esta especificação e documentos técnicos
```

**Padrões**
- Regras de negócio em **serviços** (`services.py`), nunca nas views. Views apenas recebem a entrada, chamam o serviço e renderizam.
- Permissões em **políticas** centralizadas (`policies.py`), reutilizadas por views, templates e testes.
- Máquinas de estado explícitas: cada transição valida o estado de origem, a permissão do ator e grava `LoanTransition`.
- Eventos de domínio disparam notificações e auditoria, sem acoplamento com as regras.

---

## 19. Pendências

Não há pendências na versão 1.0. Decisões consolidadas nesta versão (antes pendentes):

- O requerente pode desistir do próprio pedido até a retirada (8.3).
- Pedido pronto e não retirado expira em 5 dias corridos (8.3, 10.1).
- Avisos de atraso: 2 dias antes do vencimento e a cada 3 dias durante o atraso (10.2).
- Bolsistas de centro e de curso apenas confirmam cadastros; não cadastram usuários (seção 6).
- Alerta de equipamento sem verificação após 180 dias (7.6, 14).

---

## 20. Histórico de versões

| Versão | Data | Descrição |
|---|---|---|
| 0.1 | 23/09/2026 | Primeira versão, consolidando as decisões da fase de levantamento. |
| 0.2 | 23/09/2026 | Transferência entre laboratórios passa a ser requisitada pelo professor de destino e aprovada pelo professor de origem (7.7); diretor de centro deixa de transferir. |
| 0.3 | 23/09/2026 | Confirmado: transferência apenas dentro do mesmo centro; diretor de curso como substituto do professor de origem; diretor de centro fora da transferência. |
| 0.4 | 23/09/2026 | Localização dos equipamentos restrita a professores responsáveis e bolsistas do próprio laboratório (e ADM). |
| 0.5 | 23/09/2026 | Requerente passa a poder cancelar a própria reserva, com notificação ao professor responsável (Fase 2). |
| 0.6 | 23/09/2026 | Unidade de medida fixa por equipamento; quantidades decimais para consumíveis; alerta de estoque mínimo na unidade do item. |
| 0.7 | 23/09/2026 | Data de devolução informada na requisição (professor ajusta acima de 30 dias); termo de responsabilidade em PDF assinado obrigatório para a retirada (8.4), substituindo o comprovante impresso. |
| 0.8 | 23/09/2026 | Login com Google institucional, verificação em duas etapas e políticas de acesso por papel (4.2); termo de responsabilidade explicitamente por laboratório (8.4). |
| 1.0 | 23/09/2026 | Pendências da seção 19 confirmadas conforme as propostas; marcadores de proposta removidos. Versão base para a implementação. |
| 1.1 | 24/09/2026 | Esclarecimentos da implementação da etapa 3a (5.1): um diretor ativo por centro e por curso; atribuir papel confirma o cadastro; papéis só para usuários e unidades ativos; definição do ADM. |
| 1.2 | 24/09/2026 | Etapa 3b (4.2, 4.4 a 4.6): formato do username; bloqueio de login por identificação e por IP; link de definição de senha no cadastro pela equipe; CPF não editável pelo usuário; reativação exige nova confirmação. |
| 1.3 | 24/09/2026 | Etapa 3c (4.2): detalhes do login com Google, da verificação em duas etapas e do painel administrativo. |
| 1.4 | 24/09/2026 | Etapa 4 (7.5 a 7.7): tipos de alteração pendente; código único; inativação bloqueada com saldo emprestado/comprometido; baixa só de danificados; importação tudo ou nada; destino da transferência escolhido na requisição. |
| 1.5 | 24/09/2026 | Etapa 5 (5.3, 8.3.1, 8.4): substituto do professor assume tarefas do bolsista em laboratório sem professor; detalhes do carrinho, verificação, aprovação, devolução, atraso e rotinas. |
| 1.6 | 24/09/2026 | Etapa 6 (9 a 12): destinatários com substituição, aviso de estoque mínimo ao cruzar o limite, lembretes, agendamento das rotinas, registro e reenvio de e-mails, detalhes da auditoria e dos motivos padrão. |
| 1.7 | 23/10/2026 | Etapa de segurança e desempenho (15): CSP, limites de requisições, envios de arquivos, envio único de formulários, busca sem acentos, e-mails em segundo plano, pool de conexões e meta de 100 usuários simultâneos. |
| 1.8 | 24/10/2026 | Sem nome de usuário (4.1, 4.2): o e-mail identifica o cadastro; login por e-mail ou CPF; apelido opcional para exibição interna. |
