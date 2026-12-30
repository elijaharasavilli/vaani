# Vaani

Tokens, slips and a private page for every doctor, for small clinics. Patients book by WhatsApp, a call or a poster; the slip prints when they walk in; the doctor writes with a pen and finds every old slip next time.

New here? Read [START-HERE.md](START-HERE.md).

## What is where

| Place | What |
|---|---|
| `vaani/line.py` | The queue rule. Pure, no database. A late person lets one more go in, then late and on time people take turns |
| `vaani/room.py` | Doctor arrived, Next, Call again, Not here and Break, for the doctor and the counter |
| `vaani/tv.py` | The waiting room screen, and joining a TV with a code |
| `vaani/static/js/line.js` | The same queue rule in the browser, so the counter and its TV window go on without internet |
| `vaani/service.py` | Everything that happens in a clinic, from booking to going home |
| `vaani/settings.py` | Everything a clinic can change. No time, day or price is in the code |
| `vaani/chat.py` | Booking by conversation, for WhatsApp and calls |
| `vaani/api.py`, `owner.py`, `public.py`, `admin.py` | The doors. Each one checks who is asking |
| `vaani/jobs.py` | Reminders, people who did not come, daily numbers, daily backup |
| `vaani/records.py` | The doctor's own patients: search, copy, delete after 7 days |
| `vaani/camera.py` | A staff phone as the slip camera |
| `vaani/vault.py`, `backup.py`, `upgrade.py` | Locked photos, backups, and bringing old data up to date |
| `vaani/whatsapp.py` | WhatsApp Cloud API, only in live mode |
| `vaani/static/` | The screens. Preact and htm, no build step |
| `tools/words.txt` | Tamil and Telugu words. A clinic is English only until it switches them on (`langs` in `settings.py`). After a change: `python tools/build_words.py` |

## Tests

```
pip install -r requirements-dev.txt
python -m pytest tests
```

With `TEST_DATABASE_URL=postgresql+psycopg://...` the same tests run on PostgreSQL.

## Rules in the code

- A doctor sees only own patients' slips. The counter sees today's slip only until the patient goes home. The owner sees numbers. The All clinics page sees counts.
- Passwords and PINs are stored as scrypt hashes, device keys as SHA-256 hashes. Five wrong PINs lock, and the doctor sees them.
- The QR holds only a random code. No message names an illness or a tablet.
- Two bookings can never get the same token: the line is locked while a token is given, and the database refuses a repeated number.

## Data

- Slip photos and backups are locked with AES-256-GCM. The key is `data/secret.key`, or `VAANI_SECRET`. **Without this key nobody can open the photos or a backup.** Show it with `python -m vaani.backup key` and keep it on paper or a USB stick, away from the computer.
- The database itself (names, phones, tokens) is not locked by the app. Use disk encryption on the computer or server.
- Once a day the database is copied, and every new photo too, into `VAANI_BACKUP_DIR` when it is set. Use another drive or a synced folder. The All clinics page shows when it does not work.
- Put a backup back: set the old key, use an empty data folder, then `python -m vaani.backup restore FOLDER`.
- A doctor can delete a patient. It happens after 7 days. A copy inside older backups goes away when those are 14 days old.
- New columns and tables are added by themselves at the start. Other changes are numbered steps in `upgrade.py`.

## Without internet

The counter prints today's slips, takes arrivals and gives spare tokens from 901 to walk ins. The doctor's page goes on with the people who were waiting. Keep the pages open, both send everything when the internet is back.

## On a server

1. Point a domain to the server. Write `VAANI_PUBLIC_URL=https://your-address` and `VAANI_BACKUP_PLACE=/a/folder/on/another/disk` in `.env`. The app runs as user 1000, so that folder must belong to it: `sudo chown 1000 FOLDER`.
2. `docker compose up -d --build`
3. `docker compose exec vaani python -m vaani.make_admin yourname`, then open `/admin` and add the first clinic.

`VAANI_DEMO` must never be set there.

If the address changes later, change only `VAANI_PUBLIC_URL`. Printed slips keep working, because the QR has no address in it.

### WhatsApp

Set `VAANI_MESSAGE_MODE=live`, `VAANI_WA_TOKEN`, `VAANI_WA_SECRET`, `VAANI_WA_VERIFY`, and the number id of each clinic on the All clinics page. The webhook is `/hook/whatsapp`. Messages outside 24 hours need approved templates named `vaani_booked`, `vaani_come_now`, `vaani_late`, `vaani_leave`, `vaani_cancelled`, `vaani_slip`, `vaani_reminder`, `vaani_missed`, `vaani_code`, `vaani_report`, each with one variable in the body.

## Not done yet

- Real phone calls. The conversation works, a phone company and an Indian voice are not connected.
- WhatsApp was tested only against a stand in server, never the real one. Meta may refuse a template whose body is only one variable, so the template texts, and the few lines in `whatsapp.py` that fill them, have to be finished together with the real account. Voice notes are not understood.
- The Docker files were not run yet.
- The set up pages of the owner and the home page are in English only (`SHOW` in `home.js` brings the home page languages back). The Tamil and Telugu words need a native reader.

Preact, htm, jsQR (Apache 2.0), Lucide icons (ISC), Instrument Sans and Noto Sans (OFL) are included.
