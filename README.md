# Zoopy BW Overlay

Zoopy BW overlay is a Windows desktop app for checking PikaNetwork BedWars stats while you play. It can read Minecraft's `latest.log`, pick out players from lobby chat, fetch their stats, and show everything in a sortable Tkinter table.

The main app uses the Python standard library, so there is no runtime `pip install` step.

## What it does

- Watches a Minecraft `latest.log` and detects lobby player names
- Lets you look up a username manually
- Shows BedWars kills, deaths, KDR, final kills/deaths, FKDR, wins/losses, WLR, beds broken, and winstreak
- Uses FKDR tier colors
- Supports total, weekly, and monthly intervals plus BedWars mode filters
- Remembers players marked as GOOD
- Maps nicked names to real usernames
- Exports the current table to CSV
- Opens a player stats window or their PikaNetwork profile
- Uses a small threaded worker pool and retries/rate-limit handling for API requests

This is an unofficial tool. It is not made by or affiliated with PikaNetwork.

## Run it

You need Windows and Python 3.10 or newer.

From a terminal in the project folder:

```powershell
python main.py
```

The app should find the usual Windows Minecraft log location automatically:

```text
%APPDATA%\.minecraft\logs\latest.log
```

If it does not find the right log, use the `...` button in the app to choose `latest.log`.

## Using the app

1. Link your Discord in-game with `/linkaccount`, then obtain an API key with `/apikey`.
2. Paste the key into `PIKA_API_KEY = ""` in `main.py` (or the corresponding placeholder in the API helper scripts).
3. Start Minecraft and open PikaNetwork.
4. Open Zoopy BW Overlay.
5. Check that the log path is correct.
6. Press **Start Monitoring**.
7. Players detected in lobby chat or TAB output will be looked up.

PikaNetwork requires this key in the `X-Api-Key` header for every stats request. Keep it private and do not commit it to a public repository.

You can also type a username into the **Add** field to fetch someone directly. Click a column header to sort the table, use the search box to filter players, and right-click a row for extra actions.

## Main controls

- **Start Monitoring / Stop Monitoring** — tails the selected log
- **Clear** — removes the current player data
- **Export CSV** — saves the table to a CSV file
- **Log** — shows or lets you change the `latest.log` path
- **Interval** — total, weekly, or monthly
- **Mode** — ALL_MODES, SOLO, DOUBLES, TRIPLES, or QUADS
- **Add** — manually fetch a username
- **Search** — filters loaded rows

## Local data

`good_list.json` stores players marked as GOOD.

`nicknames.json` stores nick-to-real-name mappings.

Both files are read and updated by the app. Keep valid JSON in them if you edit them manually.

## Other files

- `main.py` — desktop app
- `PlayerDataAPI.py` — interactive profile API tester
- `LeaderboardAPI.py` — command-line API/leaderboard helper
- `LICENSE` — MIT license

You can try the profile tester with:

```powershell
python PlayerDataAPI.py
```

## Building the executable

The source is what you need to run or modify the app. If you want to make a local executable with PyInstaller:

```powershell
pip install -r requirements.txt
pyinstaller --onefile --noconsole --name ZoopyOverlay main.py
```

PyInstaller is not required for development or normal use.

## Troubleshooting

**The app cannot find my log**

Use the `...` browse button and select Minecraft's `logs/latest.log` directly.

**No players are detected**

Make sure monitoring is running and the selected log belongs to the current Minecraft session. Chat output and PikaNetwork lobby formatting can also affect detection.

**Stats are slow or fail to load**

This may be caused by network issues, PikaNetwork endpoint problems, or API rate limits. The app retries requests, but repeated failures will depend on the API and network being available.

**A console window opens**

The app hides the console window on Windows when it can. Running `main.py` normally through Python may still show a console depending on how it is launched.

## Use and contributing

Follow PikaNetwork's rules and applicable API terms. Avoid sending excessive requests and do not use this for harassment or unfair targeting.

Bug reports and pull requests are welcome. For changes, fork the repo, make a focused branch, test it locally, and open a pull request.

## License

MIT — see [LICENSE](LICENSE).

