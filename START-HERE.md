# Start here

Do these steps once. In every step, run one line, wait until it finishes, then run the next one.

## 1. Unzip

Unzip `vaani.zip`. You get a folder named `vaani-app`. Put it on the drive with free space.
Open the folder, click the address bar at the top, type `powershell` and press Enter. A blue or black window opens, already inside the folder.

## 2. Check Python

```powershell
python --version
```

It must say 3.11, 3.12, 3.13 or newer. If it says "not found", install Python from python.org and tick **Add python.exe to PATH**.

## 3. Install (once, about 2 minutes)

```powershell
python -m venv .venv
```

```powershell
.venv\Scripts\python -m pip install -r requirements.txt
```

## 4. Start the demo

```powershell
.venv\Scripts\python start.py demo 18:50
```

`18:50` shows the clinic as if it is 6:50 in the evening. Leave it out to use the real time.
If Windows asks about the firewall, allow **Private networks**, then your phone can open it too.

Open this in Chrome: http://localhost:8000/app

| Who | How |
|---|---|
| Clinic username | `malar-clinic` |
| Clinic password | `malar-demo-1` |
| PIN for everybody in the demo | `2580` |
| Your own page, http://localhost:8000/admin | `elijah` and `vaani-demo-boss` |

To stop, press Ctrl and C in the window. To start again, use only step 4.
The demo is made new when it is older than 2 hours, so nothing you type in the demo is kept.

## 5. Try one session (20 minutes)

1. **Two windows.** Open Chrome as Selvi (front desk). Open an Incognito window as Dr. A. Kavitha.
2. Front desk: choose a person in "To come", press **Print slip**. In the print window you can choose "Save as PDF".
3. Doctor: press **Next**. Look at the front desk: the patient moved to "Collect" by itself.
4. Doctor: arrow keys show old slips. Press the star on one.
5. Front desk: in "Now", take a photo (any picture), choose next visit, UPI, **Tablets given, finish**.
6. Clinic owner > **Try it**: write `hi` like a patient on WhatsApp. Then **Rush**: 60 people book at once.
7. Clinic owner > **Poster** > Open the booking page. Book like a patient.
8. Front desk > a patient in "Now" > **Use my phone as the camera**. Scan the code with your phone. Now the phone takes the slip photos.
9. Doctor > **Patients**: search an old patient, open the slips.
10. Switch the Wi-Fi off on a second device, or stop the server for a minute: Next, slip printing and walk ins go on.
11. Waiting room: on the "Who is using this?" page, open **Waiting room screen** and press **Start the screen with sound**. When the doctor presses Next, the TV says the token and the name in English. If it does not, see "The TV does not say the name" below.
12. Owner > **Settings**: change the timings. Nothing is fixed.

On your phone (same Wi-Fi), open the address that the window shows after "On a phone".

## The TV does not say the name

The voice comes from the computer that is joined to the TV. Clinic owner > **Settings** > **TV screen** > **Play** tells you which voice it has.

- No voice found: in Windows open Settings, Time and language, Speech, Add voices, **English (India)**. Then close and open the browser.
- Microsoft Edge usually has more English voices than Chrome. Try the TV page in Edge if the names sound wrong.
- The screen needs one press on **Start the screen with sound** after every restart. Browsers do not allow sound before that.

## Updating to a new version

1. Stop the demo with Ctrl and C. Copy the new files over this folder.
2. `.venv\Scripts\python -m pip install -r requirements.txt`
3. Start it again. The data of the old version is brought up to date by itself, and a copy is kept first.

## Good to know

- Test mode: no WhatsApp message and no call leaves this computer.
- On a phone over Wi-Fi the QR camera does not open, because browsers allow it only on https or localhost. Taking a photo of a slip works.
- To print without the print window every time, make a Chrome shortcut with `--kiosk-printing` at the end of Target. Set the clinic printer as the default printer first.
