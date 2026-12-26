# Video script

Target: about 7 minutes. The limit is 5 to 8. **Say** lines are a guide; use your own words, because the review call will test them.

## Before recording

1. Push the repository and check that its link opens in a private browser window.
2. In your current project folder, run `docker compose down`. This keeps your data. **Do not add `-v`.**
3. Open **two** Git Bash windows in an empty folder and run these two lines in each. They give the recording an empty database and an empty alert list, and leave your own data alone:
   ```
   export COMPOSE_PROJECT_NAME=sounding-demo
   export MSYS_NO_PATHCONV=1
   ```
   Window 1 runs the system. Window 2 is for the other commands.
4. Open these files in your editor, in this order: `web/src/components/AlertList.tsx`, `api/app/routes.py`, `api/app/auth.py`, `api/app/alerts.py`, `api/app/db.py`, `api/app/live.py`, `api/app/config.py`, `api/app/rules.py`.
5. Make the text large, close private tabs and turn off notifications.
6. Read every file you will show. Practise once with a timer.

## 1. Start it (0:00 to 1:15)

**Do:** show the README on GitHub, then run:

```
git clone https://github.com/AshwinJR21/Sounding.git
cd Sounding
docker compose up
```

**Say:**
> "Hi, I'm Ashwin, and this is Sounding. An operator on shore decides whether to bring an unmanned boat home by looking at a screen. The danger is a frozen sensor: it repeats its last good value and looks healthy. Sounding checks each number before you trust it.
>
> This is a fresh clone, and this is the only command. It starts the database, a message broker, the API, a boat simulator and the web page. The first build needs internet. After that, it doesn't."

**Do:** if the build is slow, cut the wait and show "build shortened" on screen. Open `http://localhost:3000`.

## 2. Use it (1:15 to 3:50)

**Normal (about 25 s). Do:** type a wrong password first, then log in as `operator`.

> "A wrong password gives a clear message. Now I'm the operator. The line at the top answers the main question: can I trust what I see? Three sensors, all LIVE. Each card shows the value, its age, its state as a word and a colour, and the last sixty seconds."

**A frozen sensor (about 40 s). Do:** open **Fault simulator** in the top bar. Under GPS, switch on **Freeze**. Point at the "Same value in a row" bar as it fills. When the alert opens, press Acknowledge. Then switch Freeze off.

> "I'm freezing the GPS. It still sends new messages with new times, so a simple check would call it healthy. But a moving boat can't report exactly the same position ten times. After about nine seconds it turns FROZEN, the value goes grey and an alert opens. I acknowledge it, and my username and the time are saved. Acknowledging doesn't close it. The alert closes when the fault ends."

**The link drops (about 55 s). Do:** press **Cut the link**, wait about 20 seconds, then press **Reconnect the link**.

> "Now the whole link drops. The motion sensor goes silent first, because it should report twenty times a second. Then the other two, and the top line says possible link loss.
>
> I'm restoring the link. The boat sends its stored readings, oldest first. Data is arriving, but it's old, so the cards say DELAYED, not LIVE. They turn LIVE only when fresh readings arrive. Old data never looks live."

**Bad input and the viewer (about 35 s). Do:** in window 2, run `cd Sounding`, then the first command, and let it finish (about 20 s). Then run the other two.

```
docker compose exec broker sh /samples/send_readings.sh

curl -s -o /dev/null -c ~/viewer.txt -H "Content-Type: application/json" \
  -d '{"username":"viewer","password":"Viewer@Boat27"}' http://localhost:3000/auth/login
curl -X POST -b ~/viewer.txt http://localhost:3000/alerts/1/acknowledge
```

> "These are bad readings: missing fields, impossible values, a time in the future. Each is refused with a reason, and nothing crashes.
>
> Hiding a button isn't security, so here I skip the page and call the API as the viewer. The server refuses: only operators can acknowledge alerts."

## 3. How it works (3:50 to 5:00)

**Do:** follow one Acknowledge click through the code.

| Show | Say |
|---|---|
| `AlertList.tsx` line 78, then 24 | "Let's follow one Acknowledge click. The button calls this function, which posts to the API. nginx passes it on." |
| `routes.py` line 90 | "It arrives here. This line asks for an operator before anything else runs." |
| `auth.py` line 83, then 54 | "The token only proves who you are. The role is looked up on the server, so editing a token or a request can't make you an operator." |
| `alerts.py` line 100 | "The acknowledgement goes to the database first, and only then into memory. If the database is down, the operator gets an error, never a false success." |
| `db.py` line 90 | "This row is the log: which alert, who and when. A second attempt gets 'already acknowledged'." |
| `live.py` line 70 | "The change goes to every open page over the WebSocket. That's why the button turned into my name." |

## 4. What I did (5:00 to 6:20)

**Do:** show `config.py` lines 47 to 58, then `rules.py` line 95, then the README results table.

> "Every limit fits its sensor. A steady battery is fine, because it changes slowly and reports in ten-millivolt steps. In three thousand simulated ten-minute runs, a healthy battery repeated itself at most twenty-five times, so the limit is thirty. The motion sensor always jitters. In a simulated hour it never repeated once, so twenty repeats, about a second, is a fault.
>
> This line does the most important job: a late or old reading can never be LIVE.
>
> I measured ten runs of each fault. Nothing was missed, and there were no false alerts in ten minutes. A frozen battery takes about twenty-eight seconds. That's slow, but a shorter limit would risk false alarms.
>
> My main decision was MQTT, because it's close to how real boats send data. It cost me one more service, broker accounts and duplicate handling.
>
> Claude Code wrote the code, tests and documents from my build instructions. I chose the login rule, the battery limit, the order stored readings are sent and MQTT. There are fifty-two automated tests, and I checked it myself by [**say only what you really did, for example: reading each file, trying to break the roles with curl, running it offline**]."

## 5. Internet off (6:20 to 6:55)

**Do:** turn off Wi-Fi and show it is off. In window 1, press Ctrl+C, then run:

```
docker compose down
docker compose up
```

Reload the page and log in again. Open the browser's Network tab and show that only `localhost` appears.

> "Wi-Fi is off. I stop everything and start it again with the same command. It works, and the browser only talks to this machine. No outside fonts, scripts or images."

## 6. What still fails (6:55 to 7:30)

**Do:** show "What still fails" in the README.

> "A moored boat with a coarse GPS could look frozen. If only one motion axis sticks, I miss it. Readings sent while the API is down are lost. There's no HTTPS, the demo passwords are public, and old readings are never deleted.
>
> Next I'd add clock synchronisation, HTTPS with real accounts, and automatic clean-up of old data. Thanks for watching."

## After recording

1. Check that the video is 5 to 8 minutes long and your voice is clear.
2. Upload it as **unlisted** and open the link in a private window.
3. Stop the demo with `docker compose down` in window 1. In your own project folder, using a new terminal, `docker compose up` brings your data back.
