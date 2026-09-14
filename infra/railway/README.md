# Typebot + Evolution API no Railway, sem MinIO

Três serviços, cada um na sua pasta, construídos direto deste repositório:

| Pasta | Serviço | Porta |
|---|---|---|
| `typebot-builder/` | editor dos fluxos | 3000 |
| `typebot-viewer/` | onde os fluxos rodam | 3000 |
| `evolution-api/` | ponte com o WhatsApp | 8080 |

Nenhum deles depende de MinIO ou S3.

## Por que três pastas e não um arquivo só

- **Um `railway.json` configura um serviço**, não um projeto. Não existe arquivo
  que o Railway leia do Git e transforme em três serviços.
- **O Railway não lê `docker-compose.yml` do repositório** pra criar serviços. No
  máximo importa um arrastando o arquivo pro painel — e isso não fica versionado
  nem se atualiza com `git push`.
- **O `railway.json` e o `docker-compose.yml` da raiz são do Django.** Mexer
  neles derruba o deploy do sistema da empresa.

Cada pasta tem um `Dockerfile` de uma linha (a imagem oficial) e um
`railway.json`. Os `watchPatterns` fazem cada serviço só redeployar quando a
pasta dele muda — sem isso, todo push no Django reconstruiria os três.

## Por que o template antigo continuava travando

O mais provável: **as variáveis do Typebot ainda apontavam pro MinIO apagado.**
O template grava `S3_ENDPOINT`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `S3_BUCKET` e
afins como referência ao serviço do MinIO (`${{MinIO.…}}`). Apagando o MinIO,
as referências ficam sem destino e o deploy falha do mesmo jeito.

Por isso o passo 2 abaixo manda apagar os serviços antigos inteiros, e não só os
blocos do MinIO.

## O que o Typebot perde sem S3

Os **dados** do Typebot — fluxos, respostas, resultados, usuários — ficam no
PostgreSQL. Isso não muda nada.

O que para de funcionar é **upload de arquivo**: o bloco "Upload de arquivo" nos
fluxos e o envio de imagem/vídeo do computador dentro do editor. O Typebot não
tem opção de guardar upload em disco local — é S3 ou nada. Imagem e vídeo por
**link** (URL) continuam funcionando normalmente.

---

## Passo a passo

### 1. Enviar estes arquivos pro GitHub

```bash
git push origin main
```

O Railway constrói a partir do GitHub, então é isso que "envia" a configuração.
Os passos seguintes são feitos uma vez só, no painel.

### 2. Limpar o template antigo

No projeto do Railway, apague os serviços que vieram do template: Typebot Builder,
Typebot Viewer, MinIO e MinIO Init. **Não apague o Postgres nem o Django.**

### 3. Criar os dois bancos

No serviço **Postgres**, abra a aba de consulta (Data → Query) e rode o conteúdo
de [`criar-bancos.sql`](criar-bancos.sql):

```sql
CREATE DATABASE typebot;
CREATE DATABASE evolution;
```

Sem aba de consulta, dá pelo terminal com a `DATABASE_PUBLIC_URL` do Postgres:

```bash
psql "COLE_AQUI_A_DATABASE_PUBLIC_URL" -f infra/railway/criar-bancos.sql
```

### 4. Gerar os dois segredos

```bash
openssl rand -base64 24   # ENCRYPTION_SECRET do Typebot (sai com 32 caracteres)
openssl rand -hex 32      # AUTHENTICATION_API_KEY da Evolution API
```

Guarde os dois só no painel do Railway — **nunca em arquivo do repositório**.

### 5. Criar os três serviços

Pra cada um, nesta ordem: **typebot-builder → typebot-viewer → evolution-api**.

1. **+ New → GitHub Repo →** este repositório.
2. Renomeie o serviço exatamente como está na tabela do topo
   (`typebot-builder`, `typebot-viewer`, `evolution-api`) — as variáveis abaixo
   se referem a eles pelo nome.
3. **Settings → Source → Root Directory:** `infra/railway/<nome-do-serviço>`
4. **Settings → Config-as-code → Railway config file:**
   `/infra/railway/<nome-do-serviço>/railway.json`
5. **Settings → Networking → Generate Domain**, com a porta da tabela do topo.
6. **Variables:** as da seção do serviço, logo abaixo.
7. **Deploy.** Espere ficar verde antes de criar o próximo — builder e viewer
   rodam migração no mesmo banco, e os dois ao mesmo tempo podem se atropelar.

Nas variáveis, `${{Postgres.PGUSER}}` e afins supõem que o serviço do banco se
chama **Postgres**. Se o seu tiver outro nome, troque nas referências.

---

## Variáveis de cada serviço

### typebot-builder

| Variável | Valor |
|---|---|
| `PORT` | `3000` |
| `DATABASE_URL` | `postgresql://${{Postgres.PGUSER}}:${{Postgres.PGPASSWORD}}@${{Postgres.PGHOST}}:${{Postgres.PGPORT}}/typebot` |
| `ENCRYPTION_SECRET` | o gerado no passo 4 (**o mesmo no viewer**) |
| `NEXTAUTH_URL` | `https://${{RAILWAY_PUBLIC_DOMAIN}}` |
| `NEXT_PUBLIC_VIEWER_URL` | `https://${{typebot-viewer.RAILWAY_PUBLIC_DOMAIN}}` |
| `ADMIN_EMAIL` | o seu e-mail |
| `DISABLE_SIGNUP` | `false` agora; `true` depois de criar a sua conta |

**Login precisa de e-mail.** O Typebot entra por link mágico enviado por e-mail
(ou por GitHub/Google, se configurados). Sem SMTP, o editor sobe mas ninguém
consegue entrar:

| Variável | Exemplo |
|---|---|
| `SMTP_HOST` | `smtp.gmail.com` |
| `SMTP_PORT` | `465` |
| `SMTP_SECURE` | `true` |
| `SMTP_USERNAME` | o e-mail que envia |
| `SMTP_PASSWORD` | senha de app (no Gmail: Conta Google → Segurança → Senhas de app) |
| `NEXT_PUBLIC_SMTP_FROM` | `Feny <o-mesmo-email@gmail.com>` |

### typebot-viewer

| Variável | Valor |
|---|---|
| `PORT` | `3000` |
| `DATABASE_URL` | igual ao do builder |
| `ENCRYPTION_SECRET` | **o mesmo** do builder |
| `NEXTAUTH_URL` | `https://${{typebot-builder.RAILWAY_PUBLIC_DOMAIN}}` |
| `NEXT_PUBLIC_VIEWER_URL` | `https://${{RAILWAY_PUBLIC_DOMAIN}}` |

### evolution-api

| Variável | Valor |
|---|---|
| `PORT` | `8080` |
| `SERVER_TYPE` | `http` |
| `SERVER_PORT` | `8080` |
| `SERVER_URL` | `https://${{RAILWAY_PUBLIC_DOMAIN}}` |
| `AUTHENTICATION_API_KEY` | o gerado no passo 4 |
| `DATABASE_ENABLED` | `true` |
| `DATABASE_PROVIDER` | `postgresql` |
| `DATABASE_CONNECTION_URI` | `postgresql://${{Postgres.PGUSER}}:${{Postgres.PGPASSWORD}}@${{Postgres.PGHOST}}:${{Postgres.PGPORT}}/evolution` |
| `DATABASE_CONNECTION_CLIENT_NAME` | `evolution` |
| `CACHE_REDIS_ENABLED` | `false` |
| `CACHE_LOCAL_ENABLED` | `true` |
| `TYPEBOT_ENABLED` | `true` |
| `TYPEBOT_API_VERSION` | `latest` |

Sem Redis de propósito: o cache local basta pra um número de WhatsApp, e é um
serviço a menos pra quebrar na subida.

**Recomendado:** um volume no serviço (Settings → Volumes) montado em
`/evolution/instances`. É onde a Evolution guarda arquivos de mídia recebidos; o
disco do Railway é apagado a cada deploy, e sem volume eles somem junto.

### No serviço do Django (o que já existe)

Pra o sistema da empresa falar com a Evolution e receber os fechamentos do agente:

| Variável | Valor |
|---|---|
| `EVOLUTION_API_BASE_URL` | `https://${{evolution-api.RAILWAY_PUBLIC_DOMAIN}}` |
| `EVOLUTION_API_KEY` | `${{evolution-api.AUTHENTICATION_API_KEY}}` |
| `EVOLUTION_API_INSTANCE` | o nome da instância que você criar na Evolution |
| `WHATSAPP_IA_WEBHOOK_TOKEN` | `openssl rand -base64 32` — o mesmo vai no cabeçalho `X-Webhook-Token` do bloco de webhook no Typebot (ver README da raiz) |

---

## Depois que tudo estiver verde

1. **Fixe as versões.** Troque o `latest` dos três `Dockerfile` pela versão que
   subiu (aparece no log do deploy) — builder e viewer sempre na mesma — e faça
   um commit. A partir daí, atualizar é uma decisão, não um acidente.
2. **Ligue o `DISABLE_SIGNUP=true`** no builder assim que a sua conta existir.
3. **Healthcheck** ficou de fora de propósito: caminho errado de healthcheck é
   deploy que nunca fica verde — exatamente o tipo de travamento que motivou
   isto aqui. Com os três no ar, dá pra acrescentar com calma.
