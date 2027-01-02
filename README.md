# Clinturn

Tokens, slips and a private page for every doctor, for small clinics. Patients book by WhatsApp, a missed call or a poster; the slip prints when they walk in; the doctor writes with a pen and finds every old slip next time.

![The front desk: the clinic now, today's queue, and the slip of the next patient](docs/front-desk.jpg)

https://github.com/user-attachments/assets/fd1b259b-0abb-4b07-8740-0952da1e830e

People in the film: Microsoft Rocketbox (MIT).

![The doctor's page: the patient inside, and every old slip](docs/doctor.jpg)

Malar Clinic and everybody in these pictures are invented.

## Features

- **Booking** by WhatsApp words, a missed call, a web page or at the counter. One line for all of them.
- **A fair queue.** A late person lets one more go in, then late and on time people take turns. Seniors can go sooner.
- **Paper stays.** The slip prints when the patient walks in, the doctor writes with a pen, and a photo keeps it for the next visit.
- **A private page for every doctor.** The counter sees today's slip only until the patient goes home. The owner sees numbers, not slips.
- **Next visit.** The date comes from a tick on the slip, the message goes three days before, and the patient answers 1, 2 or 3.
- **The waiting room TV** shows the token and says it.
- **No internet for a while?** Next, slips and walk ins go on at the counter.
- **Several branches,** one doctor in two of them, one WhatsApp number.

## Install and run it

You need Python 3.11 or newer. On Windows, in the folder of the project:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python start.py demo 18:50
```

Slower, with every step explained: [START-HERE.md](START-HERE.md). For a real server: [server/README.md](server/README.md). The names of all settings: [.env.example](.env.example).

## How to use it, with an example

1. Open http://localhost:8000/app. Clinic `malar-clinic`, password `malar-demo-1`. They belong to the invented demo only.
2. Choose **Selvi**, the front desk, PIN `2580`. Pick a name under *To come* and press **Print slip**.
3. Open a second, private window as **Dr. A. Kavitha**, same PIN. Her next patient and all the old slips are there. Press **Next**.
4. Look at the front desk again: the line moved by itself.
5. Sign in as the **Clinic owner** and open *Try it*. Write `hi` like a patient on WhatsApp, and book a token.

## How it works

One Python server (FastAPI) with one database: SQLite on a laptop, PostgreSQL if you like. The screens are Preact without a build step, and they hear every change at once over an open line. Names, phones and photos lie locked in the database. Each request is checked on the server: who is asking, from which clinic, and may this person see it.

## What is where

| Place | What |
|---|---|
| `app/line.py` | The queue rule. Pure, no database. A late person lets one more go in, then late and on time people take turns |
| `app/room.py` | Doctor arrived, Next, Call again, Not here and Break, for the doctor and the counter |
| `app/tv.py` | The waiting room screen, and joining a TV with a code |
| `app/static/js/line.js` | The same queue rule in the browser, so the counter and its TV window go on without internet |
| `app/service.py` | Everything that happens in a clinic, from booking to going home |
| `app/settings.py` | Everything a clinic can change. No time, day or price is in the code |
| `app/chat.py` | Booking by conversation, for WhatsApp and calls |
| `app/branches.py` | One business, several clinics: who may look into which branch, one doctor in two, one shared WhatsApp number |
| `app/camera.py` | The staff phone: photos of slips, and scanning a QR so that the laptop prints |
| `app/guard.py` | Limits for sign in and booking, and the alarm on Telegram |
| `app/calls.py` | Phone calls. Normal plan: a missed call sends the booking link. Premium: the assistant asks name and age and gives the token |
| `app/admin.py` | The All clinics page: plans, prices, bills, demos. The only place where a price is |
| `app/api.py`, `owner.py`, `public.py`, `admin.py` | The doors. Each one checks who is asking |
| `app/brand.py` | The name and email of the product. The only place to change them |
| `phone.txt` | One line, the phone number for the home page. Not in git. On a server use `APP_PHONE` |
| `app/sample.py`, `demo.py`, `practice.py` | Invented patients: the sample clinic, a demo in a doctor's clinic name, practice for new staff |
| `app/jobs.py` | Reminders, people who did not come, daily numbers, daily backup |
| `app/again.py`, `nexts.py` | The next visit: the date, the message three days before, the answers 1, 2, 3, and who has to be called |
| `app/merge.py` | Two records of one person become one, by the doctor, with undo |
| `app/static/js/boxes.js` | The next visit boxes on the slip, and how the browser reads a photo of them. Nothing goes to another service |
| `app/records.py` | The doctor's own patients: search, copy, delete after 7 days |
| `app/vault.py`, `backup.py`, `upgrade.py` | Locked photos, backups, and bringing old data up to date |
| `app/whatsapp.py` | WhatsApp Cloud API, only in live mode |
| `app/offsite.py`, `server/` | The server kit: install, update, https, and the locked backup that leaves the server every night |
| `app/static/js/papers.js` | The papers: leaflet for doctors, staff page, installation list |
| `app/static/` | The screens. Preact and htm, no build step |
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
- A demo or practice clinic never sends a message, and only such a clinic can be deleted by the app.
- Feedback is read by the owner only. The name is hidden unless the patient allows a call.
- The database cannot search inside a locked name. Compare in Python: `service.search`.
- A second code protects the All clinics page (`security.second_ok`). `sudo clinturn password` switches it off when the phone is lost.
- The app never decides by name and age who somebody is. The staff choose from the list, or scan the old slip.
- The phone number is never printed on a slip. What the camera read in the boxes counts only after a person said yes.
- No price on the website or on a clinic's page. `tests/test_v14.py` checks it.
- The voice of a caller is never stored. The words are deleted after a week.
- The QR holds only a random code. No message names an illness or a tablet.
- Two bookings can never get the same token: the line is locked while a token is given, and the database refuses a repeated number.

## Data

- Slip photos and backups are locked with AES-256-GCM. The key is `data/secret.key`, or `APP_SECRET`. **Without this key nobody can open the photos or a backup.** Show it with `python -m app.backup key` and keep it on paper or a USB stick, away from the computer.
- Names, phone numbers, the problem in the patient's words and all messages are locked in the database since 1.6 (AES-SIV, the same key). Token numbers, times, fees, ages and the names of doctors are not. Whoever has the whole server also has the key, so protect the server login.
- Once a day the database is copied, and every new photo too, into `APP_BACKUP_DIR` when it is set. Use another drive or a synced folder. The All clinics page shows when it does not work.
- Put a backup back: set the old key, use an empty data folder, then `python -m app.backup restore FOLDER`.
- A doctor can delete a patient. It happens after 7 days. A copy inside older backups goes away when those are 14 days old.
- New columns and tables are added by themselves at the start. Other changes are numbered steps in `upgrade.py`.

## Without internet

The counter prints today's slips, takes arrivals and gives spare tokens from 901 to walk ins. The doctor's page goes on with the people who were waiting. Keep the pages open, both send everything when the internet is back.

## On a server

One Ubuntu 24.04 server, one command: `sudo bash clinturn/server/install.sh`. Every step from the account to the backup is in [server/README.md](server/README.md). After that `sudo clinturn` shows what you can do.

`APP_DEMO` must never be set there. If the address changes later: `sudo clinturn address NEW`. Printed slips keep working, because the QR has no address in it.

`compose.yml` is another way, with PostgreSQL. It was not run yet, and the nightly backup to Telegram is only for the way above.

### WhatsApp

Set `APP_MESSAGE_MODE=live`, `APP_WA_TOKEN`, `APP_WA_SECRET`, `APP_WA_VERIFY`, and the number id of each clinic on the All clinics page. The webhook is `/hook/whatsapp`. Messages outside 24 hours need approved templates named `clinic_booked`, `clinic_link`, `clinic_come_now`, `clinic_late`, `clinic_leave`, `clinic_cancelled`, `clinic_slip`, `clinic_reminder`, `clinic_new_date`, `clinic_missed`, `clinic_code`, `clinic_report`, each with one variable in the body.

Before 1.3 the settings began with `VAANI_`. Those still work.

### Phone calls

No phone company is connected yet. When one is chosen, a small bridge sends each step of a call to `/hook/call`, signed like this: header `X-Call-Signature: sha256=` and the HMAC of the body with `APP_CALL_SECRET`.

`{"to": "the clinic's number", "from": "the caller", "id": "number of the call", "event": "start" | "heard" | "end", "text": "what was said, or the keys"}`

The answer is `{"action": "reject" | "say" | "end" | "none", "say": ["sentence"], "lang": "en"}`. The number of each clinic is on the All clinics page.

## Not done yet

- The staff phone was tested with Chrome's stand in camera, not with a real phone and a real printer.
- Real phone calls. Missed calls and the conversation work in the app. The phone company, speech to text and an Indian voice are not connected.
- WhatsApp was tested only against a stand in server, never the real one. Meta may refuse a template whose body is only one variable, so the template texts, and the few lines in `whatsapp.py` that fill them, have to be finished together with the real account. Voice notes are not understood.
- The server kit was tested with stand-ins for systemd and Telegram, not on a real Oracle server. The Docker files were not run yet.
- The set up pages of the owner and the home page are in English only (`SHOW` in `home.js` brings the home page languages back). The Tamil and Telugu words need a native reader.

Preact, htm, jsQR (Apache 2.0), Lucide icons (ISC), Instrument Sans and Noto Sans (OFL) are included.

Copyright Elijah Arasavilli. All rights reserved, see [LICENSE](LICENSE).
