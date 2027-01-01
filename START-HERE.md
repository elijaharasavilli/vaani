# Start here

Do these steps once. In every step, run one line, wait until it finishes, then run the next one.

## 1. Unzip

Unzip `clinturn-1.7.0.zip`. You get a folder named `clinturn`. Put it on the drive with free space.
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
| Your own page, http://localhost:8000/admin | `elijah` and `all-clinics-1` |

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

## Show it to somebody (5 minutes)

Before they come: start the demo, open Chrome as Selvi, open http://localhost:8000/tv in a second window, press **Start the screen with sound**, and check that you hear the voice.

1. **Poster.** Clinic owner > Poster. Let them scan the QR with their own phone (same Wi-Fi as your laptop) and book a token.
2. **Slip.** Front desk: open their name in "To come", press **Print slip**.
3. **TV.** Press **Next**. The TV shows the token and says the name.
4. **Late patient.** Press **Doctor arrived** for Dr. Senthil. B1 is missing, so B2 goes in. Print B1 now and press Next: B3, then B1.
5. **Doctor.** Incognito window, Dr. A. Kavitha. The old slips are open. The front desk cannot open this page.
6. **Everybody at once.** Clinic owner > Try it > Rush.

Say this honestly if they ask: WhatsApp and phone calls are in test mode, they are connected when a clinic joins.

## Languages

Everything is in English. When a clinic wants Tamil or Telugu for its patients: Clinic owner > **Settings** > **Features** > **Languages for patients**. Then the poster, the booking page, the messages and the slip get that language too. The TV speaks English for now.

## Try what is new in 1.7 (15 minutes)

To see the new sample patients, delete the folder `demo-data` once and start the demo again. Sign in as Selvi (front desk).

1. **Seniors go in sooner.** In "Waiting", people from 65 have the mark **Senior**. Open one far down the list and press **Let this patient go sooner**: 2 others go in, then this one. **Undo** is in the small message. The button works for small babies, pregnant women and anybody who cannot sit long. **Go next** puts somebody first. The TV says the name twice and slowly, and never says why. Changes: Clinic owner > Settings > **Queue**.
2. **No phone.** Press **Walk in** and type `Muru`. Two people named Murugan come up, with age, area and last visit. Tap one: nothing more to type. Every slip has a patient number like P-1205, and never a phone number. Next time scan the old slip and press **Give token and print**, on the laptop or on the staff phone.
3. **The same person twice.** Sign in as Dr. Kavitha > Patients > open one > **Same person twice?** It can be undone.
4. **Next visit boxes.** Print a slip, tick a box with a pen, and take the photo at the counter (or with the staff phone). The app shows the date, and you press **Yes**. A written number is shown big, and you check it. On a closed day it gives the next open day.
5. **WhatsApp 3 days before.** The message asks: 1 book for me, 2 another day, 3 not coming. Pressing 1 gives the token at once. People without WhatsApp are on the page **Calls**.

**Your own slip design does not change by itself.** In a design that was saved before, the boxes and the patient number are off. Clinic owner > **Slip** > What to print: set them to **Print** and drag them to an empty place. The boxes need 84 × 17 mm.

## What came in 1.6 (15 minutes)

1. **Branches.** Sign in as Clinic owner. On top you see T. Nagar and Velachery, and the page **Branches** shows both. Lock brings you home. Dr. A. Kavitha sits in both and opens the old slips in both. The branch has its own login: `malar-velachery`, same password and PIN. A new branch: http://localhost:8000/admin > the clinic > **Add a branch**.
2. **One WhatsApp number for both.** On the All clinics page open the branch and switch on "Same WhatsApp and call number". Then Clinic owner > **Try it** asks "Which branch?".
3. **Phone scans, laptop prints.** Front desk > Settings > **Staff phone** > Connect a phone, and scan the code with your phone (same Wi-Fi). Press **Scan QR**. Without https the camera cannot open by itself, so press **Take a photo of the QR**. On the server with https it opens directly. Clinic owner > Settings > **Features** chooses: ask on the phone, print at once, or ask on the laptop.
4. **Own paper.** Clinic owner > **Slip** > **Own size**, type the width and height, then **Only name and age**.
5. **Second code.** On http://localhost:8000/admin press **Set it up**. Do this on the real server on the first day.

To print without the print window: see the last lines of this page.

## What came in 1.5 (5 minutes)

1. **Papers.** Your page, http://localhost:8000/admin > **Papers**. The leaflet for the doctor and the page for the counter are in English and Telugu, the list for the day of installation is for you. Press **Print or save as PDF**, paper A4, and switch on **Background graphics**.
2. **Server.** When you have the Oracle account, follow [server/README.md](server/README.md).

## What came in 1.4 (10 minutes)

1. **Missed call.** Clinic owner > **Try it** > **Missed call** > Give a missed call. The WhatsApp message appears. Open its link: it already knows the phone number.
2. **Talking assistant.** Same page, **Phone call** > Call the clinic. Type or speak: the doctor, a name, an age, yes. You get a token. Try 0 for the front desk too.
3. **Calls.** Sign in as Selvi (front desk) > **Calls**. Call back whoever needs it, and put a name right.
4. **Normal or Premium.** Your page, http://localhost:8000/admin > a clinic > **Plan and price**. Normal: a missed call sends the link. Premium: the assistant talks.
5. **Bill.** Same page > **Bills**. Press **UPI ID** once and type yours. Then **New bill** > Print or save as PDF.

Prices are only on your own page. The home page and the clinics never show them.

## What came in 1.3 (10 minutes)

1. **Add a clinic.** Open http://localhost:8000/admin, press **Add a clinic**. Five steps: name and logo, doctors, slip, timings, check. The right side shows their TV, slip and poster while you type.
2. **Demo in one minute.** Same page, **Demos**. Type a doctor's clinic name, add the logo if you have it, press **Make the demo**. The whole app now carries that clinic's name, with invented patients. It deletes itself after 2 days.
3. **Logo and colour.** Clinic owner > Settings > **Logo and colour**. The same place has the switch for the small "Runs on Clinturn" line.
4. **Practice.** Front desk > Settings > **Start practice**. New staff can press everything. Nobody there is real and the real queue does not move.
5. **Feedback.** Front desk: finish one patient. Open that patient's page and give stars. Only the clinic owner sees it: Today > **Feedback**.

## What came in 1.2 (10 minutes)

Open Chrome as Selvi (front desk). Open http://localhost:8000/tv in a **second window of the same Chrome** and press **Start the screen with sound**.

1. **Doctor arrived.** Dr. Senthil is not here yet and token B1 is missing. Press **Doctor arrived**: B2 goes in and the TV calls the name.
2. **Late rule.** Now open B1 in "To come" and press **Print slip**. Press Next a few times: B3, then B1, then B4.
3. **Call again** and **Not here**, on the same line. Not here moves the patient back, the second time out of the queue.
4. **Break.** Press Break and choose the minutes. The TV shows when the doctor is back. The doctor has the same button.
5. **No internet.** On the front desk page press F12, open **Network** and change "No throttling" to **Offline**. Close nothing. Press Next on the front desk: the TV still calls the name. Change it back: everything is saved.
6. **Own sentence.** Clinic owner > Settings > TV screen > Your own sentences.
7. **Late people.** Clinic owner > Settings > Queue: 0, 1 or 2 people go in before a late person.
8. **TV with a code.** Open the /tv page in an Incognito window. It shows six numbers. Type them in Settings > Join a TV.

For a real clinic without internet: join the TV with an HDMI cable to the counter laptop, extend the screen, and keep both windows open.

## The TV does not say the name

The voice comes from the computer that is joined to the TV. Clinic owner > **Settings** > **TV screen** > **Play** tells you which voice it has.

- No voice found: in Windows open Settings, Time and language, Speech, Add voices, **English (India)**. Then close and open the browser.
- Microsoft Edge usually has more English voices than Chrome. Try the TV page in Edge if the names sound wrong.
- The screen needs one press on **Start the screen with sound** after every restart. Browsers do not allow sound before that.

## Updating to a new version

1. Stop the demo with Ctrl and C. Copy the new files over this folder.
   From 1.2 or older: also delete the old folder `vaani` inside it. The code is now in `app`. Do not delete `data`.
2. `.venv\Scripts\python -m pip install -r requirements.txt`
3. Start it again. The data of the old version is brought up to date by itself, and a copy is kept first. After the update to 1.3 every device signs in once more.

## Good to know

- Test mode: no WhatsApp message and no call leaves this computer. Missed calls and the assistant can only be tried on the page **Try it** until a phone company is connected.
- On a phone over Wi-Fi the QR camera does not open, because browsers allow it only on https or localhost. Taking a photo of a slip works.
- To print without the print window every time, make a Chrome shortcut with `--kiosk-printing` at the end of Target. Set the clinic printer as the default printer first.
