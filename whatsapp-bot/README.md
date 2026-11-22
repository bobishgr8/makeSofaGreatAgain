# WhatsApp bot

Unofficial WhatsApp bot (via [Baileys](https://github.com/WhiskeySockets/Baileys)) that:

- Replies to direct messages with the welcome menu from the Figma flow. It asks the backend who the
  sender is (`POST /api/internal/whois` at `BACKEND_URL`), greets them by name and shows their role's
  menu: social workers get find furniture / check status / view all / help, donors get donate / track
  / view all / help, and unknown numbers get all six options. People reply with a number and get a
  link to the right page; messages about donating get the donation form link straight away. Group
  messages are ignored. Each incoming message prints one `[in]` line (last 4 digits only, no text).
- Sends one-to-one notifications for the backend (`POST /internal/send` with `{to, text, image?}`;
  with an image URL the text becomes its caption): the
  backend's `send_notifications` job turns each status change into a message (`backend/app/notifications.py`).
- Posts an announcement into a WhatsApp group/announcement channel when the Flask backend tells it a
  furniture listing was approved (`POST /internal/announce`).

This logs in as a real WhatsApp account (use a spare/burner number, not a personal one) rather than
using Meta's official Business API, because the official API cannot send or receive messages in
groups or channels at all. That also means it runs against WhatsApp's terms of service — the number
can in theory be banned, so don't use a number you care about.

## Setup

1. `cp .env.example .env` and fill in `INTERNAL_SECRET` (any random string — must match the backend's
   `WHATSAPP_BOT_SECRET`).
2. `npm install`
3. `npm start`
4. Scan the printed QR code with the bot's WhatsApp number: **Linked Devices > Link a device**.
5. Once connected, add that number to your WhatsApp group (or as an admin of your announcement
   channel), then fetch its JID:
   ```
   curl -H "X-Internal-Secret: <your secret>" http://localhost:4001/internal/groups
   ```
6. Copy the matching `jid` into `.env` as `GROUP_JID`, then restart (`npm start`).

The login session persists in `auth_state/` (gitignored) so you don't need to rescan the QR code on
every restart, unless the number gets logged out remotely.

## Backend integration

The Flask backend calls `POST /internal/announce` (with header `X-Internal-Secret`) when an admin
approves a furniture listing. See `backend/app/whatsapp.py`.

## Hosting on a VM

The bot must stay connected to WhatsApp and keep `auth_state/` on disk, so it needs an always-on
machine (not Cloud Run). Google's free tier includes one `e2-micro` VM in `us-west1`, `us-central1`
or `us-east1`; the project needs billing enabled (Firebase Blaze plan). The region doesn't matter
for a bot.

The bot's API listens on `127.0.0.1` only. While the backend still runs on a laptop, one SSH tunnel
connects them in both directions and nothing is opened to the internet.

**1. Create the VM (from your laptop, with the gcloud CLI):**

```bash
gcloud compute instances create refurbish-bot --project=<PROJECT_ID> --zone=us-central1-a \
  --machine-type=e2-micro --image-family=debian-12 --image-project=debian-cloud \
  --boot-disk-size=30GB --boot-disk-type=pd-standard
```

**2. Copy the bot over** (code only: not `node_modules/`, `.env` or `auth_state/`):

```bash
cd whatsapp-bot
gcloud compute scp --zone=us-central1-a --recurse index.js package.json package-lock.json deploy refurbish-bot:/tmp
```

**3. Install it (on the VM: `gcloud compute ssh refurbish-bot --zone=us-central1-a`):**

```bash
curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash - && sudo apt-get install -y nodejs
sudo useradd --system --create-home refurbish
sudo mkdir -p /opt/refurbish-bot && sudo cp -r /tmp/index.js /tmp/package.json /tmp/package-lock.json /tmp/deploy /opt/refurbish-bot/
cd /opt/refurbish-bot && sudo npm ci --omit=dev && sudo chown -R refurbish: /opt/refurbish-bot
node -e "console.log(require('crypto').randomBytes(24).toString('hex'))"   # the new secret
sudo -u refurbish nano /opt/refurbish-bot/.env
```

`.env` on the VM:

```
INTERNAL_SECRET=<the new secret>
WEB_ORIGIN=<where the web app lives, e.g. http://localhost:3000 for now>
HELP_WHATSAPP=<team number>
BACKEND_URL=http://localhost:5000
GROUP_JID=<optional>
```

**4. Link WhatsApp on the VM.** Stop the bot on your laptop first: two running copies would both
answer every message. On the phone, remove the laptop under **Linked devices**. Then on the VM:

```bash
cd /opt/refurbish-bot && sudo -u refurbish node --env-file=.env index.js   # scan the QR, wait for "connection open", Ctrl+C
sudo cp deploy/refurbish-bot.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now refurbish-bot
journalctl -u refurbish-bot -f    # live logs
```

**5. Connect your laptop's backend.** Set `WHATSAPP_BOT_SECRET` in `backend/.env` to the new secret
(keep `WHATSAPP_BOT_URL=http://localhost:4001`), restart the backend, and keep this tunnel open
while you work:

```bash
gcloud compute ssh refurbish-bot --zone=us-central1-a --ssh-flag="-N" --ssh-flag="-L 4001:localhost:4001" --ssh-flag="-R 5000:localhost:5000"
```

`-L` lets the backend reach the bot; `-R` lets the bot reach the backend for name lookups. Without
the tunnel the bot still answers messages (everyone gets the guest menu) and notifications wait in
the outbox. Check with `curl localhost:4001/health`.

**Updating the code:** repeat step 2, then on the VM `sudo cp -r` the files from `/tmp` into `/opt/refurbish-bot/`,
`sudo chown -R refurbish: /opt/refurbish-bot` and `sudo systemctl restart refurbish-bot`.

When the backend moves to Cloud Run it can't use the tunnel; the bot will then need HTTPS in front
of it (for example Caddy) and `HOST=0.0.0.0`.
