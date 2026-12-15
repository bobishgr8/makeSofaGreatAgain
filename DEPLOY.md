# Deploying Refurbish

`refurbish-cb71d` is **UAT**: every push to `main` deploys there automatically (see
"Automatic deploys" below). It doubles as the launch site if the site password is removed. Prod
will be a separate Firebase/GCP project deployed from the same repository, later.

How the pieces run on the internet:

| Piece | Where | Address |
|---|---|---|
| Web app | Firebase Hosting | https://refurbish-cb71d.web.app |
| API (Flask) | Cloud Run `refurbish-api`, Singapore (`asia-southeast1`) | Behind the web app: Hosting forwards `/api/**` and `/auth/**` to it (`firebase.json`) |
| Background jobs | Cloud Scheduler, every 10 minutes | Calls `POST /api/internal/run-jobs` |
| WhatsApp bot | VM `refurbish-bot` (`us-central1-a`) | See `whatsapp-bot/README.md`, "Hosting on a VM" |

**Site password.** While `SITE_PASSWORD` is set on Cloud Run, the whole site (sign-in included)
asks for it first, and the API refuses every call without the cookie it gives
(`backend/app/site_lock.py`). Remove it to open the site. The bot and scheduler endpoints have
their own secrets and are not affected.

Commands are one line each so they paste into PowerShell or bash. Project: `refurbish-cb71d`.

## One-time setup

**1. Turn on the services** (Cloud Run, building, secrets, scheduler):

```
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com cloudscheduler.googleapis.com --project refurbish-cb71d
```

**2. Store the secrets.** Pick the site password yourself (long, shared with pilot users). Generate
the scheduler token with
`node -e "console.log(require('crypto').randomBytes(24).toString('hex'))"`. The bot secret is the
`INTERNAL_SECRET` already in the VM's `/opt/refurbish-bot/.env`. For each, write the value to a
file, create the secret from it, then delete the file:

```
gcloud secrets create site-password --data-file=site-password.txt --project refurbish-cb71d
gcloud secrets create scheduler-token --data-file=scheduler-token.txt --project refurbish-cb71d
gcloud secrets create whatsapp-bot-secret --data-file=whatsapp-bot-secret.txt --project refurbish-cb71d
```

(A trailing newline in the file is fine: the backend trims it.)

**3. Let Cloud Run read them** (the default compute service account, which runs the API):

```
gcloud projects add-iam-policy-binding refurbish-cb71d --member serviceAccount:748682132208-compute@developer.gserviceaccount.com --role roles/secretmanager.secretAccessor
```

**4. Deploy the API** (builds `backend/Dockerfile` in the cloud; no Docker needed locally):

```
gcloud run deploy refurbish-api --source backend --region asia-southeast1 --allow-unauthenticated --project refurbish-cb71d --set-env-vars "FIREBASE_PROJECT_ID=refurbish-cb71d,WEB_ORIGIN=https://refurbish-cb71d.web.app,HELP_WHATSAPP=<team number digits>,BOT_WHATSAPP=<bot number digits>" --set-secrets "SITE_PASSWORD=site-password:latest,INTERNAL_SCHEDULER_TOKEN=scheduler-token:latest,WHATSAPP_BOT_SECRET=whatsapp-bot-secret:latest"
```

`--allow-unauthenticated` is needed for Firebase Hosting to forward requests; the site password
and Firebase sign-in protect the data. If it asks to create an Artifact Registry repository, say
yes. On Cloud Run the API uses its own service identity, so no key file is uploaded
(`backend/.gcloudignore` keeps `.env` and JSON files out).

**5. Deploy the web app:**

```
cd frontend
npm run build
cd ..
firebase deploy --only hosting --project refurbish-cb71d
```

`npm run build` reads `frontend/.env` (Firebase web config) and `frontend/.env.production`, which
points the API at the same origin.

**6. Check it:** open https://refurbish-cb71d.web.app. You should get the password page; after it,
sign in as usual.

**7. Schedule the background jobs.** Get the API's own address, then create the job with the
scheduler token from step 2:

```
gcloud run services describe refurbish-api --region asia-southeast1 --project refurbish-cb71d --format "value(status.url)"
gcloud scheduler jobs create http refurbish-jobs --location asia-southeast1 --schedule "*/10 * * * *" --http-method POST --uri "<API address>/api/internal/run-jobs" --headers "X-Internal-Token=<scheduler token>" --project refurbish-cb71d
```

Run it once by hand to check: `gcloud scheduler jobs run refurbish-jobs --location asia-southeast1 --project refurbish-cb71d`.

## Connecting the WhatsApp bot

Cloud Run can't use the laptop's SSH tunnel, so the bot needs an HTTPS address. Caddy on the VM
gets a free certificate for `136-115-161-85.sslip.io` (sslip.io turns the IP into a hostname). Until
this is done, notifications wait in the outbox and nothing is lost.

**a. Keep the VM's IP and open HTTPS** (from the laptop):

```
gcloud compute addresses create refurbish-bot-ip --addresses 136.115.161.85 --region us-central1 --project refurbish-cb71d
gcloud compute instances add-tags refurbish-bot --tags https-bot --zone us-central1-a --project refurbish-cb71d
gcloud compute firewall-rules create allow-bot-https --allow "tcp:80,tcp:443" --target-tags https-bot --project refurbish-cb71d
```

**b. Install Caddy on the VM** (`gcloud compute ssh refurbish-bot --zone=us-central1-a`):

```
sudo apt-get install -y debian-keyring debian-archive-keyring apt-transport-https curl
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | sudo tee /etc/apt/sources.list.d/caddy-stable.list
sudo apt-get update && sudo apt-get install -y caddy
printf '136-115-161-85.sslip.io {\n\treverse_proxy 127.0.0.1:4001\n}\n' | sudo tee /etc/caddy/Caddyfile
caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
sudo systemctl restart caddy
curl https://136-115-161-85.sslip.io/health
```

The bot keeps listening on localhost only; Caddy is the one public door, and every bot endpoint
except `/health` needs the secret.

**c. Point the bot at the hosted API:** in `/opt/refurbish-bot/.env` set
`BACKEND_URL=https://refurbish-cb71d.web.app` and `WEB_ORIGIN=https://refurbish-cb71d.web.app`, then
`sudo systemctl restart refurbish-bot`.

**d. Point the API at the bot:**

```
gcloud run services update refurbish-api --region asia-southeast1 --project refurbish-cb71d --update-env-vars WHATSAPP_BOT_URL=https://136-115-161-85.sslip.io
```

The laptop tunnel is no longer needed. A laptop backend can use the same `WHATSAPP_BOT_URL` and
`WHATSAPP_BOT_SECRET`; both backends share one Firestore outbox, so whichever runs the jobs sends.

## Automatic deploys (UAT)

Two GitHub Actions workflows deploy every push to `main`. No key is stored in GitHub: they sign
in to Google Cloud as `github-deployer@refurbish-cb71d.iam.gserviceaccount.com` through Workload
Identity Federation, and the pool only trusts this repository (by id) on `main`.

| Workflow | Runs on | Does |
|---|---|---|
| `.github/workflows/deploy-uat.yml` | push to `main` (not bot-only or docs-only pushes) | Backend tests on the Firestore emulator and the frontend build (`npm run build -- --mode uat`, config in `frontend/.env.uat`); only if both pass: `gcloud run deploy` the API, then `firebase deploy` Hosting, Firestore rules and indexes, Storage rules |
| `.github/workflows/deploy-bot.yml` | push to `main` that changes `whatsapp-bot/` | Copies the code to the VM, runs `whatsapp-bot/deploy/install.sh` (keeps `.env` and `auth_state/`, so no QR rescan), waits for `/health` to say connected; if not within 2 minutes, puts the previous version back |

Both can also be started by hand from the repository's Actions tab ("Run workflow").

- **Rules in the repo win:** each deploy overwrites `firestore.rules`, `storage.rules` and the
  indexes in `firestore.indexes.json`. Change them in the repo, not in the console.
- **A broken API version never takes traffic:** the workflow deploys it with no traffic (tag
  `candidate`), checks `/api/health` on the tag's address, and only then sends traffic to it. Cloud Run
  alone is not enough: it calls a revision ready once gunicorn starts, even if every request crashes.
- **Roll back the API:** `gcloud run revisions list --service refurbish-api --region asia-southeast1 --project refurbish-cb71d`,
  then `gcloud run services update-traffic refurbish-api --to-revisions <revision>=100 --region asia-southeast1 --project refurbish-cb71d`.
  The next push sends traffic to the newest revision again.
- **Roll back the web app:** Firebase console, Hosting, release history, "Roll back".
- **Matching settings:** the API ships `backend/matching_settings.example.json` (placeholder numbers,
  allowed through `backend/.gcloudignore`): matching works but rankings are not the real ones. For the
  real ones, store the private file as a secret, mount it on the service and set `MATCHING_SETTINGS_FILE`
  to its path.

**One-time setup** (once per project; prod repeats it):

```
gcloud services enable iamcredentials.googleapis.com sts.googleapis.com oslogin.googleapis.com --project refurbish-cb71d
gcloud iam service-accounts create github-deployer --project refurbish-cb71d --display-name "GitHub Actions deployer (UAT)"
```

Project roles for `github-deployer`: `run.sourceDeveloper`, `serviceusage.serviceUsageConsumer`,
`logging.viewer`, `firebasehosting.admin`, `firebaserules.admin`, `datastore.indexAdmin`,
`firebase.viewer`, `compute.viewer` (`gcloud projects add-iam-policy-binding refurbish-cb71d --member serviceAccount:github-deployer@refurbish-cb71d.iam.gserviceaccount.com --role roles/<role>`).
Also `iam.serviceAccountUser` on `748682132208-compute@developer.gserviceaccount.com` (the API's and
the VM's runtime account), and `compute.osAdminLogin` on the `refurbish-bot` instance only, with OS
Login turned on for that instance (`enable-oslogin=TRUE` metadata).

```
gcloud iam workload-identity-pools create github --location global --project refurbish-cb71d --display-name "GitHub Actions"
gcloud iam workload-identity-pools providers create-oidc github-actions --location global --workload-identity-pool github --project refurbish-cb71d --issuer-uri https://token.actions.githubusercontent.com --attribute-mapping "google.subject=assertion.sub,attribute.repository_id=assertion.repository_id,attribute.ref=assertion.ref" --attribute-condition "assertion.repository_id == '1323759236' && assertion.ref == 'refs/heads/main'"
gcloud iam service-accounts add-iam-policy-binding github-deployer@refurbish-cb71d.iam.gserviceaccount.com --project refurbish-cb71d --role roles/iam.workloadIdentityUser --member "principalSet://iam.googleapis.com/projects/748682132208/locations/global/workloadIdentityPools/github/attribute.repository_id/1323759236"
```

## Day to day

- **Ship changes:** push to `main`; the workflows above deploy them. By hand, if ever needed: step 4
  (`gcloud run deploy refurbish-api --source backend --region asia-southeast1 --project refurbish-cb71d`;
  settings and secrets carry over) and step 5.
- **Change the site password:** `gcloud secrets versions add site-password --data-file=site-password.txt --project refurbish-cb71d`, then redeploy the API (it reads secrets at start). Everyone is asked for the new one.
- **Open the site (remove the password):** `gcloud run services update refurbish-api --region asia-southeast1 --project refurbish-cb71d --remove-secrets SITE_PASSWORD`.
- **API logs:** `gcloud run services logs read refurbish-api --region asia-southeast1 --project refurbish-cb71d`.

## Costs

Cloud Run, Cloud Scheduler (3 jobs) and Secret Manager stay within their free tiers at pilot size;
the image storage is a few cents a month. The bot VM is free-tier, and its reserved IP is billed
while in use like any external IP (about US$3 a month). Keep a budget alert on the billing account.
