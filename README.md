# Bot de vendas — O ÚLTIMO OXIDE (@oultimooxide_bot)

Bot do Telegram para vender keys do Oxide: Survival Island (celular)
com atendimento automático: o cliente escolhe o plano, paga via Pix
(Mercado Pago) e recebe a key sozinho, sem o Douglas precisar atender.

> ⚠️ Nenhum token ou key real está neste projeto. Os tokens ficam só
> em variáveis de ambiente e as keys ficam só no arquivo `keys.txt`,
> que nunca deve ser enviado para o Git nem para outras pessoas.

## Planos e preços

| Plano | Preço |
|---|---|
| Primeira compra para testar | R$ 25 |
| 24 horas | R$ 35 |
| 7 dias | R$ 99 |
| 15 dias | R$ 145 |
| 30 dias | R$ 190 |

🎁 A cada 2 indicações o cliente ganha desconto — o bot só avisa
isso no menu; o controle das indicações ainda não é automático
(o cliente fala com o suporte para resgatar).

## Como funciona

1. O cliente manda `/start` no bot e escolhe um plano nos botões.
2. O bot cria um pagamento Pix no Mercado Pago e manda o QR code
   e o Pix copia e cola.
3. O Mercado Pago avisa o webhook quando o pagamento é aprovado.
4. O webhook pega uma key do estoque (`keys.txt`), marca como usada
   e envia a key ao cliente no Telegram. O pedido fica `delivered`.
5. Se o estoque acabar, o bot avisa o cliente e o pedido fica
   `out_of_stock` para o Douglas resolver manualmente.

## Arquivos

- `bot.py` — bot do Telegram (polling), planos, Pix e comandos de admin.
- `webhook.py` — servidor Flask que recebe a confirmação do Mercado Pago.
- `payments.py` — criação e consulta de pagamentos Pix no Mercado Pago.
- `config.py` — planos, preços e leitura das variáveis de ambiente.
- `keys_store.py` — estoque de keys (`keys.txt` / `keys_used.txt`).
- `orders_store.py` — pedidos (`orders.json`).
- `requirements.txt` — dependências Python.
- `.env.example` — modelo das variáveis de ambiente (copiar e preencher).
- `keys.txt.example` — modelo do estoque de keys.

## 1. Token do bot no Telegram (BotFather)

O bot já existe: **O ÚLTIMO OXIDE — @oultimooxide_bot**, criado no
BotFather. Para ligar a IA/código a ele, é preciso o token:

1. No Telegram, abra o **@BotFather**.
2. Envie `/mybots`, escolha **O ÚLTIMO OXIDE**.
3. Toque em **API Token** e copie o token (um código comprido).
4. Se o token tiver vazado ou você não o encontrar, use
   **Revoke current token** no BotFather para gerar um novo.

Guarde esse token como `TELEGRAM_BOT_TOKEN`. Não mande o token no
chat do WhatsApp/Telegram — use o cofre seguro do Muse ou cole
direto no servidor onde o bot vai rodar.

## 2. Token de acesso do Mercado Pago

1. Entre na sua conta do Mercado Pago (a que o Douglas já tem).
2. Vá em **Seu negócio → Configurações → Credenciais**
   (ou https://www.mercadopago.com.br/developers/panel/credentials).
3. Copie o **Access Token de produção** (começa com `APP_USR-`).
   Não use o token de teste para vendas reais.
4. Guarde como `MERCADO_PAGO_ACCESS_TOKEN`.

O dinheiro das vendas cai na conta do Mercado Pago e de lá o
Douglas transfere para a Caixa Econômica, como já faz hoje.

## 3. Estoque de keys

1. Copie o modelo: `cp keys.txt.example keys.txt`
2. Abra `keys.txt` e coloque **uma key por linha, com o plano antes**
   (plano, TAB, key). Exemplo:
   ```
   teste	OXIDE-AAAA-1111
   7d	OXIDE-BBBB-2222
   30d	OXIDE-CCCC-3333
   ```
   Planos: `teste`, `24h`, `7d`, `15d`, `30d`. O bot só entrega key
   do mesmo plano que o cliente comprou.
3. Quando uma key é entregue, ela sai de `keys.txt` e vai para
   `keys_used.txt` com data, pedido e usuário — nunca é entregue
   duas vezes.

O Douglas também pode adicionar keys sem mexer no arquivo, pelo
Telegram: `/addkey 7d SUA-KEY-AQUI` (só funciona para o admin;
 troque `7d` pelo plano da key: teste, 24h, 7d, 15d ou 30d).
Para ver o estoque: `/estoque`.

## 4. Como rodar

```bash
cd telegram-bot-oultimooxide
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Preencha as variáveis (copie o .env.example e complete):
export TELEGRAM_BOT_TOKEN="..."
export MERCADO_PAGO_ACCESS_TOKEN="..."
export ADMIN_TELEGRAM_ID="..."   # id numérico do Douglas no Telegram
export MP_WEBHOOK_URL="https://seu-servidor.com/webhook/mercadopago"

# Em dois terminais (ou dois processos):
python bot.py
python webhook.py
```

Para descobrir o `ADMIN_TELEGRAM_ID` (id numérico do Douglas):
mande uma mensagem para o bot **@userinfobot** no Telegram — ele
responde com o seu id. Só esse id pode usar `/estoque` e `/addkey`.

## 5. Webhook: precisa estar na internet pública

O Mercado Pago só consegue confirmar o pagamento se chamar o
webhook numa URL pública com HTTPS. Rodar só no computador de casa
ou no celular **não basta**.

Opções comuns:
- Uma VPS (ex.: Hetzner, DigitalOcean) com domínio + HTTPS.
- Render / Railway / Fly.io, com o `webhook.py` publicado e a URL
  pública colocada em `MP_WEBHOOK_URL`.
- Para testar, um túnel temporário (ex.: ngrok) e a URL do túnel
  em `MP_WEBHOOK_URL` — só para teste, não para vendas reais.

Depois de publicar, confira:
- `GET https://seu-servidor.com/health` responde `{"ok": true}`.
- No painel do Mercado Pago, faça um pagamento de teste e veja
  se o pedido vira `delivered` e a key chega no Telegram.
- **Teste primeiro com valores baixos / conta de teste do Mercado
  Pago antes de vender de verdade.**

## Comandos

| Comando | Quem pode usar | O que faz |
|---|---|---|
| `/start` | todos | Mostra os planos e o botão de suporte |
| `/meuspedidos` | todos | Lista os pedidos do cliente |
| `/ajuda` | todos | Ajuda rápida |
| `/estoque` | só o admin | Quantas keys disponíveis / entregues |
| `/addkey <plano> <key>` | só o admin | Adiciona uma key ao estoque do plano (teste, 24h, 7d, 15d, 30d) |

## O que ainda falta para ir ao ar

1. `TELEGRAM_BOT_TOKEN` do @oultimooxide_bot (BotFather).
2. `MERCADO_PAGO_ACCESS_TOKEN` de produção.
3. `ADMIN_TELEGRAM_ID` do Douglas.
4. Lista de keys reais em `keys.txt`.
5. Servidor público com HTTPS para o webhook (`MP_WEBHOOK_URL`).
6. Um pagamento de teste de ponta a ponta antes de divulgar.
