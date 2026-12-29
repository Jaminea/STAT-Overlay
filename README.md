# Zoopy BW Overlay

Local desktop client for viewing PikaNetwork BedWars stats while playing Minecraft. The app monitors `latest.log`, looks up detected players, and displays profile data in a sortable table.

## Features

- Automatic player detection from supported lobby name-list and `/who` chat output
- Manual username lookup
- BedWars stats by interval and game mode
- Search, sorting, player details, and CSV export
- Persistent GOOD markers and nickname annotations
- Optional chat shortcut that copies a compact stats summary

## Requirements

| Requirement | Details |
| --- | --- |
| Python | 3.10+ |
| UI | Tkinter/Tcl-Tk |
| API | Valid PikaNetwork API key |
| Game | Minecraft Java Edition for log monitoring |

The main app uses Python's standard library; no runtime packages are required.

## Quick start

Run from the repository directory:

```powershell
python main.py
```

The app selects the usual Minecraft log path automatically:

| OS | Default log |
| --- | --- |
| Windows | `%APPDATA%\.minecraft\logs\latest.log` |
| macOS | `~/Library/Application Support/minecraft/logs/latest.log` |
| Linux | `~/.minecraft/logs/latest.log` |

Use the log-path field and browse button to select another file.

## API key

The API client sends the key in the `X-Api-Key` header. The current implementation reads it from `PIKA_API_KEY` in [main.py](main.py); environment-variable or separate config-file loading is not implemented.

> Keep your key private. If a real key has been committed or shared, revoke it and issue a replacement. Removing it in a later commit does not erase it from Git history.

## Runtime model

1. The log reader tails the selected file from its current end; earlier lines are not replayed.
2. Recognized usernames are deduplicated and submitted for lookup.
3. Worker threads request BedWars leaderboard data and profile metadata.
4. Results pass through a thread-safe queue; Tk updates the table on its main thread.

| Implementation detail | Current behavior |
| --- | --- |
| Concurrent fetches | Capped at 10 workers |
| UI polling | Up to 20 results every 80 ms |
| HTTP timeout | 9 seconds |
| Retries | Up to 3 attempts; network errors back off exponentially |
| Rate limiting | HTTP 429 honors `Retry-After`, or waits 6 seconds |
| Session deduplication | One lookup per username; **Re-fetch** and **Clear** reset deduplication |

The log parser recognizes supported comma-separated name lists, `/who`-style `Players online` / `Online players` lines, and the configured `l!PlayerName` chat format. It does not parse arbitrary player mentions. If Minecraft replaces or rotates the log, stop and restart monitoring against the current file.

## Controls

| Control | Function |
| --- | --- |
| **Start / Stop Monitoring** | Start or stop tailing the selected log |
| **Add / Fetch** | Look up a valid Minecraft username |
| **Interval** | `total`, `weekly`, or `monthly` |
| **Mode** | `ALL_MODES`, `SOLO`, `DOUBLES`, `TRIPLES`, or `QUADS` |
| **Search** | Filter visible rows by username |
| **Clear** | Remove session rows and reset deduplication |
| **Export CSV** | Export visible rows in their current sort order |

Click a column heading to sort. Double-click a row to open its detail view. Right-click for profile, copy, GOOD, re-fetch, and remove actions.

Nickname mappings only change the displayed label; they do not resolve a nickname or change the account queried. Missing profile data is not proof that a player is nicked.

The chat shortcut fetches or reuses stats and copies FKDR, WLR, maximum winstreak, and final kills to the clipboard.

## Stats and rating

The app displays kills, deaths, KDR, final kills/deaths, FKDR, wins/losses, WLR, beds destroyed, and highest winstreak. Ratios use a denominator of at least one.

Table row categories use a composite score, not a direct FKDR threshold:

| Component | Weight |
| --- | ---: |
| Capped FKDR | 35% |
| Capped WLR | 25% |
| Capped KDR | 15% |
| Kills-per-final-kill efficiency | 10% |
| Beds per match | 10% |
| Match win rate | 5% |

The score also applies a low-volume adjustment based on final-kill count. Detail-view accent colors use raw FKDR thresholds instead, so the two colors may differ.

## Local data and exports

| File | Contents |
| --- | --- |
| `good_list.json` | GOOD-marked usernames |
| `nicknames.json` | Nick-to-real-name display annotations |

Both files are read and written relative to the current working directory. Keep them valid JSON when editing manually.

CSV export includes the `Player` model fields, including `found` and `error`; it exports visible rows only. Search-filtered-out players are excluded.

## Repository

| File | Purpose |
| --- | --- |
| [main.py](main.py) | Desktop app, API client, log parser, worker pool, and player model |
| [PlayerDataAPI.py](PlayerDataAPI.py) | Terminal profile lookup utility |
| [LeaderboardAPI.py](LeaderboardAPI.py) | Tkinter profile lookup utility with formatted and raw JSON views |
| [LICENSE](LICENSE) | MIT license |

The helper scripts import `PIKA_API_KEY` from `main.py` and use the same source-level key.

## Build

PyInstaller is optional:

```powershell
python -m pip install pyinstaller
pyinstaller --onefile --noconsole --name ZoopyOverlay main.py
```

The executable is written to `dist\`.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| No players appear | Confirm monitoring is active and the selected log is current. Only supported chat formats are parsed; lines written before monitoring starts are skipped. |
| No stats or an error | Check API key, network connectivity, endpoint availability, and rate limits. |
| Wrong interval or mode | New selections affect future lookups only. Re-fetch the player or clear and collect again. |
| Monitoring stops after reconnect | Stop and restart monitoring to reopen the current `latest.log`. |

## License

MIT. See [LICENSE](LICENSE).

## Push the README to GitHub

These commands stage only the README, leaving other modified files out of the commit:

```powershell
git add README.md
git commit -m "docs: refine README"
git push -u origin HEAD
```
