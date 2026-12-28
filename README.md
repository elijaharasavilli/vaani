# Vaani

Tokens, slips and a private page for every doctor, for small clinics. Patients book by WhatsApp, a call or a poster; the slip prints when they walk in; the doctor writes with a pen and finds every old slip next time.

New here? Read [START-HERE.md](START-HERE.md).

## What is where

| Place | What |
|---|---|
| `vaani/line.py` | The queue rule. Pure, no database. Late and on time people take turns |
| `vaani/service.py` | Everything that happens in a clinic, from booking to going home |
| `vaani/settings.py` | Everything a clinic can change. No time, day or price is in the code |
| `vaani/chat.py` | Booking by conversation, for WhatsApp and calls |
| `vaani/api.py`, `owner.py`, `public.py`, `admin.py` | The doors. Each one checks who is asking |
| `vaani/jobs.py` | Reminders, people who did not come, daily numbers, daily backup |
| `vaani/whatsapp.py` | WhatsApp Cloud API, only in live mode |
| `vaani/static/` | The screens. Preact and htm, no build step |
| `tools/words.txt` | Tamil and Telugu words. After a change: `python tools/build_words.py` |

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

## On a server

1. Point a domain to the server. Write `VAANI_PUBLIC_URL=https://your-address` in `.env`.
2. `docker compose up -d --build`
3. `docker compose exec vaani python -m vaani.make_admin yourname`, then open `/admin` and add the first clinic.

`VAANI_DEMO` must never be set there. The database is copied into `/data/backups` once a day, 14 copies. Copy that folder and `/data/files` to another place too.

If the address changes later, change only `VAANI_PUBLIC_URL`. Printed slips keep working, because the QR has no address in it.

### WhatsApp

Set `VAANI_MESSAGE_MODE=live`, `VAANI_WA_TOKEN`, `VAANI_WA_SECRET`, `VAANI_WA_VERIFY`, and the number id of each clinic on the All clinics page. The webhook is `/hook/whatsapp`. Messages outside 24 hours need approved templates named `vaani_booked`, `vaani_come_now`, `vaani_late`, `vaani_leave`, `vaani_cancelled`, `vaani_slip`, `vaani_reminder`, `vaani_missed`, `vaani_code`, `vaani_report`, each with one variable in the body.

## Not done yet

- Real phone calls. The conversation works, a phone company and an Indian voice are not connected.
- WhatsApp was tested only against a stand in server, never the real one. Meta may refuse a template whose body is only one variable, so the template texts, and the few lines in `whatsapp.py` that fill them, have to be finished together with the real account. Voice notes are not understood.
- Changing the database tables of a running clinic needs a migration tool before the second version.
- The set up pages of the owner are in English only. The Tamil and Telugu words need a native reader.

Preact, htm, jsQR (Apache 2.0), Lucide icons (ISC), Instrument Sans and Noto Sans (OFL) are included.
