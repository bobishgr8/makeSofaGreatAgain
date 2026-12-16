# Troubleshooting

## 2026-10-29: pytest not found when running backend tests
- Symptom: `python -m pytest` fails with `No module named pytest`.
- Cause: the `python` on PATH is another tool's virtualenv, not the project's.
- Fix: run tests with the backend virtualenv: `backend/.venv/Scripts/python -m pytest`.

## 2026-10-29: 33 API tests skipped
- Symptom: `backend/tests/test_furniture_api.py` tests are skipped with `FIRESTORE_EMULATOR_HOST not set`.
- Cause: the API tests need the Firestore emulator.
- Fix: from the repo root, run `firebase emulators:exec --only firestore --project demo-refurbish "cd backend && .venv\Scripts\python -m pytest -q"`. The command inside `emulators:exec` runs under cmd, so the path needs backslashes: `.venv/Scripts/python` fails with `'.venv' is not recognized`. Delete the `firestore-debug.log` it leaves behind.

## 2026-10-31: pushed commit not visible on GitHub main
- Symptom: after a push, the commit did not appear on `main`.
- Cause: it was pushed to a new `enhanced-matching-logic` branch.
- Fix: fast-forwarded `main` to the commit and pushed `main`. This repo commits straight to `main`.

## 2026-11-15: donated items never suggested for any case
- Symptom: the social worker's Suggested matches tab showed "No suitable matches found" for every test case, while Browse furniture listed the items as available.
- Cause: `lifecycle.ineligible_reason` dropped every item whose `expectedDeliveryDate` was 3 days away or less (`is_expired`). The donor form allows any date from today, so items created with a near date were never matchable, and older test items had October dates. They still showed as available because the expiry job (`/api/internal/expire`) does not run locally without `INTERNAL_SCHEDULER_TOKEN`.
- Fix: removed the delivery-date rule (`is_expired`, `expire_stale`, `expire_if_stale`, the `expire` transition) from `backend/app/lifecycle.py`, `backend/app/furniture.py` and `backend/app/internal.py`. Items are tagged urgent on their delivery date instead (`backend/app/scoring.py`, `frontend/src/modules/matching/MatchCard.tsx`). The suggestions approval/ownership check was removed at the same time. The category check stays, as a simple same-category match.
- Found with: a read-only script that loads `create_app()`, reads both collections with the service account, and runs each case and item pair through `ineligible_reason` and `score_match`.

## 2026-11-15: standalone script fails with "Invalid certificate argument: None"
- Symptom: a script outside `backend/` calling `create_app()` raised `ValueError: Invalid certificate argument: "None"`.
- Cause: `load_dotenv()` searches from the script's own folder, so `FIREBASE_SERVICE_ACCOUNT` from `backend/.env` was never loaded.
- Fix: run the script from `backend/` and call `load_dotenv(os.path.join(os.getcwd(), ".env"))`.

## 2026-11-21: backend would not start, frontend build failed
- Symptom: every backend import failed with `ImportError: cannot import name 'validate_donor_profile'` (then `CATEGORY_LABELS`); 4 test modules could not load; `npm run build` had 23 TypeScript errors (`AdminTab`, `RoleFilter`, `furnitureSearch`, `showCase`, `Match` not found; `delivered` listed twice in `FurnitureDTO.ts`).
- Cause: the 2026-10-11 merge `7e4a565` kept one side's callers (`donors.py`, `whatsapp.py`, `AdminDashboard.tsx`, the old reservation card in `MatchList.tsx`) but the other side's definitions (`validation.py`, `config.py`, `FurnitureDTO.ts`, `MatchCard.tsx`). Server-side donation-form validation was silently dropped with it.
- Fix: restored `validate_furniture` / `validate_donor_profile` (blank values now count as "not given", since admins can switch form fields off) and `CATEGORY_LABELS` from `897aed6`; create validates in the route, edit validates in `lifecycle.plan_edit` after the ownership/status checks; restored the admin filter declarations; removed the dead "My reservations" tab (it filtered on statuses that no longer exist).
- Check after any merge: `python -m unittest discover -s backend/tests` and `cd frontend && npm run build` must both pass. Neither is run automatically.

## 2026-12-05: WhatsApp bot offline since 2026-12-01 (close code 405)
- Symptom: bot `/health` said `connected: false`; the VM log repeated `Connection closed. { statusCode: 405, shouldReconnect: true }` about 56,000 times in two days; 56 outbox messages ended `failed` after 5 attempts.
- Cause: WhatsApp refuses clients that report an old web version, and the version built into Baileys 6.7.24 (the last 6.x) had gone stale. The bot also reconnected instantly on every close, so the refusals turned into a tight loop.
- Fix: `whatsapp-bot/index.js` now asks `fetchLatestBaileysVersion()` for the current version on every connect (logs `Connecting as WhatsApp …`) and waits 2 s, 4 s, … up to 5 min between reconnects. The existing session reconnected without a new QR scan.
- Watch for: Baileys 7 is the maintained line; if 405s return even with the fetched version, upgrade (breaking changes). When copying files to the VM, check the `gcloud compute scp` step succeeded before installing from `/tmp`: a stale `/tmp/index.js` from an earlier copy got installed once.

## 2026-12-17: approved social workers sent to "This page isn't for your account" on reload
- Symptom: opening or reloading a protected page directly (e.g. `/cases/new`) as an approved social worker redirected to `/unauthorized`; clicking through from the dashboard worked.
- Cause: `ProtectedRoute` ran its claims check while Firebase was still restoring the session (user `null`), stored "not authorised", and rendered that stale answer as soon as the user arrived, before the check re-ran.
- Fix: the decision is stored with the uid it was made for and only used for that user; until then the route shows "Loading…".

## 2026-12-17: emulator tests fail with "Could not start Firestore Emulator, port taken"
- Symptom: a second `firebase emulators:exec` run on Windows fails at once; port 8080 is held by a `java.exe`.
- Cause: on Windows `emulators:exec` (and a stopped `emulators:start`) can leave the Firestore emulator's Java process running after the CLI exits.
- Fix: find it with `netstat -ano | findstr :8080` and stop that PID (check it is the emulator's `java.exe` first). A full local stack that can't touch real data: `firebase emulators:start --only auth,firestore --project demo-refurbish`, the backend with `FIRESTORE_EMULATOR_HOST=127.0.0.1:8080 FIREBASE_AUTH_EMULATOR_HOST=127.0.0.1:9099 FIREBASE_PROJECT_ID=demo-refurbish FIREBASE_SERVICE_ACCOUNT=`, and the frontend with `VITE_USE_EMULATORS=1 VITE_FIREBASE_PROJECT_ID=demo-refurbish`.
