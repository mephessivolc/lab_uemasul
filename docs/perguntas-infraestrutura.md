# Perguntas para a equipe de infraestrutura

Objetivo: definir o que fica sob responsabilidade da TI e o que fica com o
responsável pelo sistema, antes da implantação. Sugestão: enviar este
documento e preencher as respostas junto com a TI.

## 1. A máquina

1. Sistema operacional e versão (ex.: Ubuntu Server 24.04)?
2. Recursos: vCPUs, memória e disco. Disco SSD? É possível ampliar depois?
3. É máquina virtual? Há **snapshots** automáticos? Com que frequência e por
   quanto tempo ficam guardados?
4. Posso instalar o **Docker** e o **Docker Compose**? Se não, quais pacotes e
   versões estão disponíveis (Python 3.14, PostgreSQL 17, Nginx)?
5. Terei acesso **sudo** (administrador) ou um usuário restrito?
6. Quem aplica as **atualizações de segurança do sistema operacional**? Há
   janela de manutenção definida?

## 2. Acesso

7. O acesso SSH é só por **chave** (sem senha)? Exige **VPN** ou só funciona
   de dentro da rede da universidade?
8. Outras pessoas da equipe do projeto poderão ter acesso? Como solicitar?

## 3. Rede, domínio e HTTPS

9. Qual será o **endereço** do sistema (ex.: `lab.uemasul.edu.br`)? Quem
   cria o registro no DNS?
10. O sistema será acessível **pela internet** ou só pela rede da
    universidade?
11. Quais **portas** ficam abertas no firewall (80 e 443)?
12. Existe um **proxy ou balanceador da universidade** na frente da máquina?
    - Se sim: quem cuida do HTTPS (ele ou a máquina)? Ele repassa o IP real
      do usuário (cabeçalho `X-Forwarded-For`)? Qual o IP dele?
13. **Certificado HTTPS:** a universidade fornece (ex.: certificado
    institucional ou curinga `*.uemasul.edu.br`) ou posso usar o
    **Let's Encrypt** (exige porta 80 acessível pela internet)?
14. Há proteção contra ataques de negação de serviço (firewall de aplicação,
    limite de conexões) na rede da universidade?

## 4. Banco de dados (PostgreSQL 17)

15. O banco roda **na mesma máquina** (em Docker, sob minha responsabilidade)
    ou num **servidor de banco da TI**?
16. Se for da TI:
    - versão do PostgreSQL (o sistema usa a 17);
    - endereço, porta, nome do banco e usuário;
    - o usuário pode **criar a extensão `pg_trgm`**, ou a TI executa
      `CREATE EXTENSION pg_trgm;` uma vez?
    - limite de conexões simultâneas (o sistema usa até ~12 em uso normal).
17. **Backup do banco:** quem faz, com que frequência, por quanto tempo fica
    guardado e **onde** (fora da máquina)? Já foi testada uma restauração?
18. Os dados ficam em território nacional / em infraestrutura da universidade
    (questão de LGPD)?

## 5. Arquivos (estáticos, fotos e termos assinados)

19. Os **arquivos estáticos** (CSS, JavaScript) são servidos pelo Nginx da
    própria máquina. Algum CDN ou servidor de arquivos da universidade deve ser
    usado no lugar?
20. Os arquivos enviados pelos usuários ficam no disco da máquina:
    - **fotos de equipamentos** (públicas);
    - **termos de responsabilidade assinados** (privados, com dados pessoais).
    Quanto espaço há para eles? Esse disco entra no **backup**? Quem faz?
21. Há um armazenamento de arquivos da universidade (ex.: compatível com S3)
    que deva ser usado?

## 6. E-mail

22. Qual **servidor SMTP** usar? Endereço, porta, tipo de segurança
    (STARTTLS/SSL), usuário e senha.
23. Qual endereço de **remetente** (ex.: `no-reply@uemasul.edu.br`)? Existe
    limite de envios por hora/dia?
24. O domínio tem SPF/DKIM configurados para esse remetente (para os e-mails
    não caírem em spam)?

## 7. Google Workspace (login com conta institucional)

25. Quem pode criar o **cliente OAuth** no Google Cloud da universidade
    (endereço de retorno: `https://<domínio>/contas/google/login/callback/`)?
    O aplicativo pode ser marcado como **interno** (só contas da UEMASUL)?

## 8. Monitoramento e incidentes

26. A TI monitora a máquina (disponibilidade, disco, CPU)? Envia alertas? Para
    quem?
27. O sistema tem um endereço de verificação de saúde (`/saude/`). Ele pode
    ser incluído no monitoramento da TI?
28. Em caso de incidente (máquina fora do ar, ataque, vazamento), qual é o
    contato e o procedimento?
29. Quem é o **encarregado de dados (LGPD)** da universidade, para validar o
    termo de uso e a política de guarda de dados?

---

## Divisão sugerida (para discutir com a TI)

| Item | TI | Responsável pelo sistema |
|---|---|---|
| Máquina, rede, firewall, DNS | ✔ | |
| Atualizações do sistema operacional | ✔ (a confirmar) | |
| Snapshots da máquina | ✔ | |
| Certificado HTTPS | ✔ se institucional | ✔ se Let's Encrypt |
| Docker, Nginx, aplicação, rotinas automáticas | | ✔ |
| PostgreSQL | ✔ se servidor da TI | ✔ se na máquina (Docker) |
| Backup do banco e dos arquivos enviados | ✔ ou compartilhado | ✔ (verificação) |
| SMTP institucional e cliente OAuth do Google | ✔ | |
| Monitoramento da máquina | ✔ | ✔ (`/saude/`) |
