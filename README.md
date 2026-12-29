# PA Nail Station chat relay
Flask relay website <-> Telegram. Env: BOT_TOKEN, OWNER_CHAT_ID, WEBHOOK_SECRET, ALLOWED_ORIGINS.
Start: gunicorn -w 1 --threads 8 -b 0.0.0.0:$PORT app:app
Webhook: setWebhook url=https://<host>/tg/<WEBHOOK_SECRET>
