# Clinturn on a server

For one person, on a Windows laptop. About 45 minutes the first time. Type one line at a time.
Never send a password, a token or the key file to anybody, and not into a chat.

## 1. The Oracle account

1. Open the Oracle Cloud Free Tier page and sign up. It needs a mobile number and a bank card for a check.
2. **Home region: India West (Mumbai) or India South (Hyderabad).** It can never be changed.
3. Before the first real clinic: in Billing, choose **Upgrade to Pay As You Go**, and make a **Budget** with an email alarm at a very small amount. Reason: Oracle may take back a free server that has little work, and a clinic app has little work at night. Free amounts stay free after the upgrade, but anything bigger costs money. For a demo with invented patients you can wait with this.

## 2. The server

Menu > Compute > Instances > **Create instance**.

| Field | Choose |
|---|---|
| Name | clinturn |
| Image | Canonical **Ubuntu 24.04** (not Minimal) |
| Shape | Ampere **VM.Standard.A1.Flex**, 1 OCPU, 6 GB. When it says "Out of capacity": VM.Standard.E2.1.Micro |
| Network | Create new virtual cloud network, and a public subnet. **Assign a public IPv4 address: yes** |
| SSH keys | Generate a key pair for me > **Save private key**. You get it only once |

Press Create and wait until it says Running. Copy the **Public IP address**.

## 3. Open the two doors

Instance page > click the **subnet** > **Security** > the Default Security List > **Add Ingress Rules**:

- Source CIDR `0.0.0.0/0`, protocol TCP, destination port `80,443`

Everything else stays closed.

## 4. Go into the server

On the laptop, in PowerShell. Write your own key file name and IP number.

```
mkdir $HOME\keys
move $HOME\Downloads\ssh-key-*.key $HOME\keys\clinturn.key
icacls $HOME\keys\clinturn.key /inheritance:r /grant:r "$($env:USERNAME):R"
scp -i $HOME\keys\clinturn.key E:\Projects\clinturn-1.7.1.zip ubuntu@YOUR-IP:
ssh -i $HOME\keys\clinturn.key ubuntu@YOUR-IP
```

The first time it asks "Are you sure": type `yes`. Now the lines are typed on the server.

## 5. Install

```
python3 -m zipfile -e clinturn-1.7.1.zip .
sudo bash clinturn/server/install.sh
```

After a few minutes it shows the address, like `https://140-238-1-2.sslip.io`, and your password **once**. Write it down.
"Not open from outside yet" means that step 3 is missing.

`sslip.io` is a free address made from the server's number. It is for demos. Do not print it on posters.

Now open `https://YOUR-ADDRESS/admin`, sign in, and press **Set it up** for the second code. Then a stolen password alone opens nothing. In Oracle too: Profile > My profile > Security, switch on two step sign in.

## 6. Backup and alarms on your Telegram

```
sudo clinturn telegram
sudo clinturn key
sudo clinturn backup
```

- `telegram` tells you what to do, and sends you a hello.
- `key` shows the key of the backups. **Write it on paper.** Without it nobody can open a backup, not even you.
- Alarms come there too: the app stopped, many wrong passwords, and each time somebody opens your All clinics page.
- `backup` sends the first one now. After that it goes every night at 00:30. The files are locked before they leave the server.

The server cannot tell you when it is dead itself. Make a free watch at a site like UptimeRobot: address `https://YOUR-ADDRESS/healthz`, every 5 minutes, email to you.

## 7. A demo for a doctor

Open `https://YOUR-ADDRESS/admin` > **Demos** > type the clinic's name > **Make the demo**. Open the demo in the browser of any laptop, phone or TV, nothing is installed there. It deletes itself after 2 days.

## Later

| When | Type |
|---|---|
| Does it run? | `sudo clinturn status` |
| New version | on the laptop: `scp` the zip as in step 4. On the server: `sudo clinturn update clinturn-1.7.1.zip`. It makes a backup first, and goes back to the old version when the new one does not start |
| You bought the .com | at the domain shop add an **A record**: name `@`, value your IP. Wait until `ping clinturn.com` shows the IP. Then `sudo clinturn address clinturn.com`. The old address keeps working |
| Password forgotten | `sudo clinturn password` |
| WhatsApp, when the account is ready | `sudo clinturn set WA_TOKEN`, then `set WA_SECRET`, `set WA_VERIFY`, and at the end `set MESSAGE_MODE` with the word `live` |
| Something is wrong | `sudo clinturn logs` |

## Move to another server, or the old one is gone

1. New server: steps 2 to 5.
2. From Telegram save the newest `.vbk` file (all its parts, `.001`, `.002`) and **all** `clinic-photos` zips into one folder, and `scp -r` it to the new server.
3. `sudo clinturn restore FOLDER`, and type the key from your paper.
4. Change the A record of the domain to the new IP, and run `sudo clinturn address clinturn.com`.

Do the restore once as practice before the first real clinic.

## What was tested

The install, update, going back, restart, alarm, backup and restore ran on Ubuntu 24.04 with stand-ins for systemd and Telegram. Not tested before the first real server: systemd itself, the https certificate from Let's Encrypt, and Oracle's own screens, which can look a little different from this text.
