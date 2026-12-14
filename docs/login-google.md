# Login com Google institucional — configuração

O login com Google só aparece quando `GOOGLE_CLIENT_ID` e `GOOGLE_CLIENT_SECRET`
estão definidos no `.env`. Sem eles, o sistema funciona normalmente com o login
por e-mail, CPF ou usuário, e as exigências de "Google obrigatório" ficam sem
efeito (ninguém perde o acesso).

## Criar o cliente OAuth (Google Cloud)

Em produção, este passo deve ser feito pela TI da universidade, no projeto do
Google Cloud vinculado ao Google Workspace institucional. Para testes em
desenvolvimento, pode ser um projeto de teste.

1. Acesse https://console.cloud.google.com/ e selecione (ou crie) o projeto.
2. Em **APIs e serviços → Tela de consentimento OAuth**, configure o app como
   **Interno** (restrito às contas da organização), com nome "Laboratórios UEMASUL".
3. Em **APIs e serviços → Credenciais → Criar credenciais → ID do cliente OAuth**,
   escolha **Aplicativo da Web**.
4. Em **URIs de redirecionamento autorizados**, cadastre o endereço de retorno:
   - desenvolvimento: `http://localhost:8000/contas/google/login/callback/`
   - produção: `https://<domínio do sistema>/contas/google/login/callback/`
5. Copie o **ID do cliente** e a **chave secreta** para o `.env`:

   ```
   GOOGLE_CLIENT_ID=...apps.googleusercontent.com
   GOOGLE_CLIENT_SECRET=...
   GOOGLE_ALLOWED_DOMAIN=uemasul.edu.br
   ```

6. Reinicie a aplicação (`docker compose up --build`).

## Regras aplicadas pelo sistema (especificação, seção 4.2)

- Só contas do domínio `GOOGLE_ALLOWED_DOMAIN`, com e-mail verificado pelo Google.
- Cadastro ativo com o mesmo e-mail: a conta Google é ligada automaticamente.
- Sem cadastro: o primeiro acesso pede CPF, telefone e usuário; o cadastro fica
  pendente de confirmação, como no autocadastro.
- Quem se cadastrou com e-mail pessoal liga a conta Google em **Meu perfil →
  Vincular conta Google**.
- O login com Google não pede a verificação em duas etapas do sistema: a conta
  institucional já tem a proteção do Workspace.
