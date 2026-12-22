"""
╔══════════════════════════════════════════════════════════════╗
║          PikaNetwork BedWars Sniper  —  v2.0                ║
║  Auto-fetches stats for every player in your BW lobby.      ║
║  Monitors latest.log  •  Thread-safe  •  Rate-limit aware   ║
╚══════════════════════════════════════════════════════════════╝

API endpoints used:
  GET /api/profile/{user}                              -> rank, guild
  GET /api/profile/{user}/leaderboard?type=bedwars…   -> all BW stats
"""

# ─── stdlib only — no pip required ───────────────────────────────────────────
import os, sys, re, time, json, csv, queue, threading, webbrowser, io
import http.client
import urllib.parse
import tkinter as tk
from tkinter import ttk, filedialog
from datetime import datetime
import ctypes


# ─── Hide Win32 console ───────────────────────────────────────────────────────
if sys.platform == "win32":
    try:
        h = ctypes.windll.kernel32.GetConsoleWindow()
        if h:
            ctypes.windll.user32.ShowWindow(h, 0)
    except Exception:
        pass

# ══════════════════════════════════════════════════════════════════════════════
#  PALETTE  ·  cyber-purple / dark
# ══════════════════════════════════════════════════════════════════════════════
BG        = "#0b0b12"
SURFACE   = "#111120"
SURFACE2  = "#18182a"
SURFACE3  = "#1e1e30"
BORDER    = "#2a2a45"
ACCENT    = "#8b5cf6"   # violet
CYAN      = "#22d3ee"
GREEN     = "#4ade80"
YELLOW    = "#facc15"
ORANGE    = "#fb923c"
RED       = "#f43f5e"
PINK      = "#ec4899"
TEXT      = "#dde3f5"
DIM       = "#5a5a80"
WHITE     = "#ffffff"

# ── FKDR tier system (tag_name, min_fkdr, hex_color) ────────────────────────
TIERS = [
    ("mythic",    10.0, "#ff2d78"),
    ("godlike",    5.0, "#f97316"),
    ("elite",      3.0, YELLOW),
    ("good",       2.0, GREEN),
    ("average",    1.0, CYAN),
    ("below",      0.0, DIM),
]

# ══════════════════════════════════════════════════════════════════════════════
#  CONSTANTS
# ══════════════════════════════════════════════════════════════════════════════
API_HOST         = "stats.pika-network.net"
PIKA_API_KEY     = ""  # Paste your PikaNetwork API key here.
MAX_THREADS      = 10
MAX_RETRIES      = 3
RETRY_BASE       = 1.5   # seconds
RATE_LIMIT_SLEEP = 6.0
POLL_MS          = 80
GOOD_LIST_FILE   = "good_list.json"
NICKNAMES_FILE   = "nicknames.json"

COLUMNS = [
    # (id,            display,       width, numeric)
    ("status",       "Status",       70,   False),
    ("username",     "Username",    140,   False),
    ("rank",         "Rank",         85,   False),
    ("guild",        "Guild",        75,   False),
    ("kills",        "Kills",        70,   True),
    ("deaths",       "Deaths",       70,   True),
    ("kdr",          "KDR",          65,   True),
    ("fk",           "FK",           65,   True),
    ("fd",           "FD",           65,   True),
    ("fkdr",         "FKDR",         65,   True),
    ("wins",         "Wins",         65,   True),
    ("losses",       "Losses",       65,   True),
    ("wlr",          "WLR",          65,   True),
    ("beds",         "Beds",         65,   True),
    ("streak",       "Streak",       65,   True),
]
COL_IDS   = [c[0] for c in COLUMNS]
COL_NAMES = {c[0]: c[1] for c in COLUMNS}

# Log patterns — PikaNetwork BW lobby TAB list format:
#   [16:04:11] [Client thread/INFO]: [CHAT] SomePlayer, OtherPlayer, Third
# Also catches /who output
_RE_CHAT_NAMELIST = re.compile(
    r"\[CHAT\]\s+((?:[A-Za-z0-9_]{3,16}(?:,\s*)?){2,})\s*$"
)
_RE_WHO = re.compile(
    r"\[CHAT\]\s+(?:Players online|Online players)[^:]*:\s*(.+)",
    re.IGNORECASE
)
_RE_VALID = re.compile(r"^[A-Za-z0-9_]{3,16}$")

# Command pattern: handles both formats:
#   Lobby: [CHAT] <Rank> Jamez ??code?? › l!PlayerName
#   Party: [CHAT] Party ? Rank Jamez: l!PlayerName
_RE_COMMAND = re.compile(
    r"\[CHAT\].*?Jamez.*?(?:›|:)\s*l!([A-Za-z0-9_]{3,16})\s*$"
)

# ══════════════════════════════════════════════════════════════════════════════
#  API  LAYER
# ══════════════════════════════════════════════════════════════════════════════

def _get(path: str) -> tuple:
    """Single HTTPS GET. Returns (http_status: int, body: dict|None, retry_after: float)."""
    try:
        conn = http.client.HTTPSConnection(API_HOST, timeout=9)
        headers = {
            "Accept": "application/json",
            "User-Agent": "PikaSniperV2",
            "X-Api-Key": PIKA_API_KEY,
        }
        conn.request("GET", path, headers=headers)
        res = conn.getresponse()
        code = res.status
        raw = res.read().decode("utf-8", errors="replace").strip()
        retry_after = 0
        try:
            retry_after = float(res.getheader("Retry-After") or 0)
        except (TypeError, ValueError):
            retry_after = 0
        conn.close()
        if code == 200 and raw:
            try:
                return code, json.loads(raw), retry_after
            except json.JSONDecodeError:
                return code, None, retry_after
        return code, None, retry_after
    except Exception:
        return 0, None, 0


def _retry_get(path: str, skip_404: bool = True) -> dict | None:
    """GET with exponential backoff + 429 handling. Returns parsed JSON or None."""
    delay = RETRY_BASE
    for _ in range(MAX_RETRIES):
        code, data, retry_after = _get(path)
        if code == 200:
            return data
        if code == 429:
            time.sleep(retry_after if retry_after > 0 else RATE_LIMIT_SLEEP)
            continue
        if code == 401:
            return None
        if skip_404 and code in (404, 400):
            return None
        if code == 0:               # network error
            time.sleep(delay)
            delay = min(delay * 2, 10)
            continue
        return None                 # any other 4xx/5xx
    return None


def fetch_bw_stats(username: str, interval: str = "total", mode: str = "ALL_MODES") -> dict | None:
    safe_username = urllib.parse.quote(username, safe="")
    path = f"/api/profile/{safe_username}/leaderboard?type=bedwars&interval={urllib.parse.quote(interval, safe='')}&mode={urllib.parse.quote(mode, safe='')}"
    return _retry_get(path)


def fetch_profile(username: str) -> dict | None:
    safe_username = urllib.parse.quote(username, safe="")
    return _retry_get(f"/api/profile/{safe_username}")


# ══════════════════════════════════════════════════════════════════════════════
#  DATA MODEL
# ══════════════════════════════════════════════════════════════════════════════

def _stat(data: dict, key: str) -> int:
    try:
        for e in data.get(key, {}).get("entries", []):
            if isinstance(e, dict) and "value" in e:
                return int(float(e["value"]))
    except Exception:
        pass
    return 0


def _ratio(a: int, b: int) -> float:
    return round(a / b, 2) if b > 0 else round(a / 1, 2)


def _strip_mc(s: str) -> str:
    return re.sub(r"§[0-9a-fk-orA-FK-OR]", "", s or "").strip()


class Player:
    """Pure data object — built on the worker thread, read on the GUI thread."""
    __slots__ = (
        "username", "rank", "guild",
        "kills", "deaths", "kdr",
        "fk", "fd", "fkdr",
        "wins", "losses", "wlr",
        "beds", "streak",
        "found", "error",
    )

    def __init__(self, username: str, bw: dict | None, prof: dict | None,
                 error: bool = False):
        self.username = username
        self.error    = error
        self.found = (
            prof is not None
            and not error
        )

        # Profile fields (best-effort)
        self.rank  = ""
        self.guild = ""
        if prof:
            # Try to get BedWars-specific rank first
            try:
                ranks = prof.get("ranks") or []
                for rank_entry in ranks:
                    if isinstance(rank_entry, dict):
                        gamemode = rank_entry.get("gamemode", "").lower()
                        if "bedwars" in gamemode:
                            self.rank = _strip_mc(rank_entry.get("displayName") or rank_entry.get("name") or "")
                            break
            except Exception:
                pass
            
            # If no BedWars rank found, try general rank as fallback
            if not self.rank:
                try:
                    ri = prof.get("rank") or {}
                    self.rank = _strip_mc(ri.get("displayName") or ri.get("human_readable_name") or "")
                except Exception:
                    pass
            
            try:
                clan = prof.get("clan") or {}
                self.guild = _strip_mc(clan.get("tag") or clan.get("name") or "")
            except Exception:
                pass

        if not self.found:
            self.kills = self.deaths = self.fk = self.fd = 0
            self.wins  = self.losses = self.beds = self.streak = 0
            self.kdr   = self.fkdr = self.wlr = 0.0
            return

        self.kills   = _stat(bw, "Kills")
        self.deaths  = _stat(bw, "Deaths")
        self.fk      = _stat(bw, "Final kills")
        self.fd      = _stat(bw, "Final deaths")
        self.wins    = _stat(bw, "Wins")
        self.losses  = _stat(bw, "Losses")
        self.beds    = _stat(bw, "Beds destroyed")
        self.streak  = _stat(bw, "Highest winstreak reached")
        self.kdr     = _ratio(self.kills,  self.deaths)
        self.fkdr    = _ratio(self.fk,     self.fd)
        self.wlr     = _ratio(self.wins,   self.losses)

    def row_values(self) -> tuple:
        if not self.found:
            NA = "—"
            return ("🎭 NICKED" if not self.error else "✗ ERR",
                    self.username, self.rank, self.guild,
                    NA, NA, NA, NA, NA, NA, NA, NA, NA, NA, NA)
        return (
            "✓",
            self.username, self.rank, self.guild,
            self.kills, self.deaths, self.kdr,
            self.fk, self.fd, self.fkdr,
            self.wins, self.losses, self.wlr,
            self.beds, self.streak,
        )

    def tier_tag(self) -> str:
        if self.error:          return "tier_err"
        if not self.found:      return "tier_nf"
        
        score = self._calculate_rating_score()
        
        # Map composite score to tier (0-10 scale)
        if score >= 8.5:        return "tier_mythic"
        elif score >= 7.0:      return "tier_godlike"
        elif score >= 5.5:      return "tier_elite"
        elif score >= 4.0:      return "tier_good"
        elif score >= 2.0:      return "tier_average"
        else:                   return "tier_below"

    def _calculate_rating_score(self) -> float:
        """
        Multi-factor rating system (0-10 scale).
        Considers: play volume, FKDR, WLR, KDR, kill consistency, bed destroys.
        """
        # ── Play Volume Filter ──
        # Players need significant playtime to be rated high
        final_kill_volume = self.fk
        total_matches = self.wins + self.losses
        
        # Penalize very low volume (new players)
        volume_penalty = 0.0
        if final_kill_volume < 20:
            return 0.5  # barely played
        elif final_kill_volume < 50:
            volume_penalty = 2.0  # new player penalty
        elif final_kill_volume < 100:
            volume_penalty = 1.0  # slight penalty
        
        # ── Stat Normalization ──
        # Cap ratios to avoid infinity/extreme values
        fkdr_normalized = min(self.fkdr, 15.0) / 15.0 * 10.0  # 0-10, capped at 15 FKDR
        wlr_normalized = min(self.wlr, 5.0) / 5.0 * 10.0      # 0-10, capped at 5 WLR
        kdr_normalized = min(self.kdr, 8.0) / 8.0 * 10.0      # 0-10, capped at 8 KDR
        
        # ── Kill Efficiency ──
        # How many kills per final kill (should be 3-5 normally)
        kill_efficiency = 0.0
        if self.fk > 0:
            kills_per_fk = self.kills / self.fk
            # 4 kills per FK is ideal; penalize if too low or too high
            kill_efficiency = max(0, 10 - abs(kills_per_fk - 4.0))
        
        # ── Bed Destruction (strategic play) ──
        bed_efficiency = 0.0
        if total_matches > 0:
            beds_per_match = self.beds / total_matches
            bed_efficiency = min(beds_per_match, 3.0) / 3.0 * 10.0  # 0-10
        
        # ── Match Win Rate (stability) ──
        # Already captured in WLR but we can emphasize it
        match_winrate = 0.0
        if total_matches > 0:
            match_winrate = (self.wins / total_matches) * 10.0
        
        # ── Composite Score ──
        # Weighted average of all factors
        composite = (
            fkdr_normalized * 0.35 +      # Final combat skill
            wlr_normalized * 0.25 +       # Consistency
            kdr_normalized * 0.15 +       # Overall combat
            kill_efficiency * 0.10 +      # Efficiency
            bed_efficiency * 0.10 +       # Strategic play
            match_winrate * 0.05          # Match win stability
        )
        
        # Apply volume penalty
        final_score = max(0.0, composite - volume_penalty)
        
        return min(10.0, final_score)


    def as_dict(self) -> dict:
        keys = ("username","rank","guild","kills","deaths","kdr",
                "fk","fd","fkdr","wins","losses","wlr","beds","streak","status")
        vals = self.row_values()
        return dict(zip(keys, vals))


# ══════════════════════════════════════════════════════════════════════════════
#  WORKER POOL
# ══════════════════════════════════════════════════════════════════════════════

class WorkerPool:
    """
    Thread-safe fetch pool.
    •  Deduplicates usernames across the session.
    •  Semaphore caps concurrent HTTP threads.
    •  Results flow to a Queue consumed by the GUI poll loop.
    •  pending_count is an atomic integer for the live counter.
    """

    def __init__(self, out_q: queue.Queue):
        self._out      = out_q
        self._sem      = threading.Semaphore(MAX_THREADS)
        self._lock     = threading.Lock()
        self._seen: set[str] = set()
        self._pending  = 0              # protected by _lock
        self._interval = "total"
        self._mode     = "ALL_MODES"

    # public
    def set_params(self, interval: str, mode: str):
        with self._lock:
            self._interval = interval
            self._mode     = mode

    def submit(self, username: str) -> bool:
        """Returns True if newly submitted, False if duplicate."""
        with self._lock:
            if username in self._seen:
                return False
            self._seen.add(username)
            self._pending += 1
        self._sem.acquire(blocking=False) or self._sem.acquire()  # always acquire
        threading.Thread(
            target=self._run,
            args=(username, self._interval, self._mode),
            daemon=True
        ).start()
        return True

    def pending(self) -> int:
        with self._lock:
            return self._pending

    def reset(self):
        with self._lock:
            self._seen.clear()
            self._pending = 0

    # private
    def _run(self, username: str, interval: str, mode: str):
        try:
            bw   = fetch_bw_stats(username, interval, mode)
            prof = fetch_profile(username)
            p    = Player(username, bw, prof)
        except Exception:
            p = Player(username, None, None, error=True)
        finally:
            self._sem.release()
            with self._lock:
                self._pending = max(0, self._pending - 1)
        self._out.put(p)


# ══════════════════════════════════════════════════════════════════════════════
#  LOG MONITOR
# ══════════════════════════════════════════════════════════════════════════════

def _parse_names(line: str) -> list[str]:
    """
    Extract Minecraft usernames from a Minecraft log line.
    Handles:
      • TAB-list broadcast:  [CHAT] Alpha, Beta, Gamma
      • /who output:         [CHAT] Players online: Alpha, Beta
      • Single chat mention: [CHAT] Alpha: hello
    """
    names = []

    # /who style first
    m = _RE_WHO.search(line)
    if m:
        raw = m.group(1)
        for tok in re.split(r"[\s,]+", raw):
            tok = tok.strip().lstrip("0123456789.)>")
            if _RE_VALID.match(tok):
                names.append(tok)
        return names

    # TAB/name-list style — multiple comma-separated names at end of line
    m = _RE_CHAT_NAMELIST.search(line)
    if m:
        for tok in re.split(r"[\s,]+", m.group(1)):
            tok = tok.strip()
            if _RE_VALID.match(tok):
                names.append(tok)

    return names


def tail_log(path: str, pool: WorkerPool, stop: threading.Event, cb, cmd_cb=None):
    """
    Tail latest.log from EOF.  cb(str) posts status messages thread-safely.
    Detects player names for fetching and commands (l!PlayerName) for auto-copy.
    Automatically reopens if the file is rotated (new Minecraft session).
    """
    if not os.path.exists(path):
        cb(f"Log not found: {path}")
        return

    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        fh.seek(0, os.SEEK_END)
        while not stop.is_set():
            line = fh.readline()
            if line:
                stripped = line.strip()
                
                # Check for commands first (l!PlayerName)
                cmd_match = _RE_COMMAND.search(stripped)
                if cmd_match and cmd_cb:
                    target = cmd_match.group(1)
                    cmd_cb(target)
                
                # Also process normal player detection
                for name in _parse_names(stripped):
                    ok = pool.submit(name)
                    if ok:
                        cb(f"Queued: {name}")
            else:
                time.sleep(0.15)


# ══════════════════════════════════════════════════════════════════════════════
#  GUI HELPERS
# ══════════════════════════════════════════════════════════════════════════════

def _default_log() -> str:
    if sys.platform == "win32":
        return os.path.join(os.environ.get("APPDATA", ""), ".minecraft", "logs", "latest.log")
    if sys.platform == "darwin":
        return os.path.expanduser("~/Library/Application Support/minecraft/logs/latest.log")
    return os.path.expanduser("~/.minecraft/logs/latest.log")


def _btn(parent, text, cmd, bg, fg=BG, font_size=10, padx=14, pady=6, width=None, bold=True):
    kw = dict(
        text=text, command=cmd,
        font=("Consolas", font_size, "bold" if bold else "normal"),
        bg=bg, fg=fg, activebackground=bg, activeforeground=fg,
        relief="flat", cursor="hand2", padx=padx, pady=pady, bd=0,
    )
    if width:
        kw["width"] = width
    b = tk.Button(parent, **kw)
    # subtle hover brightness
    def _on(e):  b.config(bg=_lighten(bg))
    def _off(e): b.config(bg=bg)
    b.bind("<Enter>", _on)
    b.bind("<Leave>", _off)
    return b


def _lighten(hex_color: str, amount: int = 20) -> str:
    """Lighten a hex colour slightly for hover effect."""
    try:
        h = hex_color.lstrip("#")
        r, g, b = int(h[0:2],16), int(h[2:4],16), int(h[4:6],16)
        r = min(255, r + amount)
        g = min(255, g + amount)
        b = min(255, b + amount)
        return f"#{r:02x}{g:02x}{b:02x}"
    except Exception:
        return hex_color


def _entry(parent, textvariable, width=22, fg=TEXT):
    e = tk.Entry(
        parent, textvariable=textvariable,
        font=("Consolas", 10), bg=SURFACE3, fg=fg,
        insertbackground=ACCENT, relief="flat", bd=0, width=width,
        highlightthickness=1, highlightcolor=ACCENT,
        highlightbackground=BORDER,
    )
    return e


def _label(parent, text, font_size=10, fg=DIM, bg=BG, bold=False, anchor="w"):
    return tk.Label(
        parent, text=text,
        font=("Consolas", font_size, "bold" if bold else "normal"),
        fg=fg, bg=bg, anchor=anchor
    )


# ══════════════════════════════════════════════════════════════════════════════
#  DETAIL POPUP
# ══════════════════════════════════════════════════════════════════════════════

class DetailWindow:
    def __init__(self, master, player: Player):
        self.win = tk.Toplevel(master)
        self.win.title(f"{player.username}  —  BedWars")
        self.win.geometry("430x540")
        self.win.configure(bg=BG)
        self.win.resizable(False, False)
        self.win.grab_set()
        self._build(player)

    def _build(self, p: Player):
        # ── accent header bar ────────────────────────────────────────────────
        tier_color = ACCENT
        for name, floor, col in TIERS:
            if p.found and p.fkdr >= floor:
                tier_color = col
                break

        hdr = tk.Frame(self.win, bg=tier_color, pady=16)
        hdr.pack(fill="x")

        _label(hdr, p.username, 20, WHITE, tier_color, bold=True, anchor="center"
               ).pack()
        sub = []
        if p.rank:  sub.append(p.rank)
        if p.guild: sub.append(f"[{p.guild}]")
        if sub:
            _label(hdr, "  ".join(sub), 11, "#ffffffcc" if True else WHITE, tier_color,
                   anchor="center").pack()

        # FKDR badge
        if p.found:
            badge_txt = f"FKDR  {p.fkdr}"
            _label(hdr, badge_txt, 13, WHITE, tier_color, bold=True,
                   anchor="center").pack(pady=(4,0))

        if not p.found:
            msg = "No BedWars data found." if not p.error else "API error — could not fetch."
            _label(self.win, msg, 11, DIM, BG, anchor="center").pack(pady=40)
            return

        # ── stats table ──────────────────────────────────────────────────────
        canvas = tk.Canvas(self.win, bg=BG, highlightthickness=0)
        canvas.pack(fill="both", expand=True, padx=0)

        groups = [
            ("Combat",   [("Kills", p.kills), ("Deaths", p.deaths), ("KDR", p.kdr)]),
            ("Finals",   [("Final Kills", p.fk), ("Final Deaths", p.fd), ("FKDR", p.fkdr)]),
            ("Records",  [("Wins", p.wins), ("Losses", p.losses), ("WLR", p.wlr)]),
            ("Other",    [("Beds Destroyed", p.beds), ("Best Streak", p.streak)]),
        ]

        for grp_name, stats in groups:
            grp_frame = tk.Frame(canvas, bg=BG)
            grp_frame.pack(fill="x", padx=20, pady=(10, 0))

            # group label
            tk.Frame(grp_frame, bg=BORDER, height=1).pack(fill="x")
            _label(grp_frame, grp_name.upper(), 8, DIM, BG).pack(anchor="w", pady=(2,4))

            for lbl, val in stats:
                row = tk.Frame(grp_frame, bg=SURFACE2)
                row.pack(fill="x", pady=1)
                _label(row, lbl, 10, DIM, SURFACE2).pack(side="left", padx=12, pady=5)
                # colour ratios
                vc = TEXT
                try:
                    fval = float(val)
                    if lbl in ("KDR", "FKDR", "WLR"):
                        if   fval >= 5.0: vc = "#ff2d78"
                        elif fval >= 3.0: vc = ORANGE
                        elif fval >= 2.0: vc = YELLOW
                        elif fval >= 1.0: vc = GREEN
                        else:             vc = CYAN
                except Exception:
                    pass
                _label(row, str(val), 11, vc, SURFACE2, bold=True,
                       anchor="e").pack(side="right", padx=12, pady=5)

        # ── open profile button ──────────────────────────────────────────────
        url = f"https://stats.pika-network.net/player/{p.username}#bedwars"
        _btn(
            self.win, "Open Stats Page  ↗",
            lambda: webbrowser.open(url),
            ACCENT, WHITE, padx=0, pady=10
        ).pack(fill="x", padx=20, pady=16)


# ══════════════════════════════════════════════════════════════════════════════
#  MAIN APPLICATION
# ══════════════════════════════════════════════════════════════════════════════

class App:
    def __init__(self, root: tk.Tk):
        self.root       = root
        self.out_q      = queue.Queue()
        self.pool       = WorkerPool(self.out_q)
        self.stop       = threading.Event()
        self.stop.set()   # monitoring inactive on launch

        # in-memory store: username → Player
        self._store: dict[str, Player] = {}

        # sort state
        self._sort_col = "fkdr"
        self._sort_rev = True

        # item-id index for O(1) update: username → treeview iid
        self._iid: dict[str, str] = {}

        # usernames marked as GOOD via right-click menu
        self._good: set[str] = set()
        self._load_good_list()

        # nicked username mappings: nicked_name → real_username
        self._nicknames: dict[str, str] = {}
        self._load_nicknames()

        # currently selected player for nick mapping
        self._selected_player = tk.StringVar()

        self._build()
        self._schedule_poll()

    # ══════════════════════════════════════════════════════════════════════
    #  UI BUILD
    # ══════════════════════════════════════════════════════════════════════

    def _build(self):
        r = self.root
        r.title("Zoopy BW Sniper |       made by Jamez with <3")
        r.geometry("1340x660")
        r.minsize(1000, 520)
        r.configure(bg=BG)

        self._build_topbar()
        self._build_toolbar()
        self._build_nick_panel()
        self._build_tree()
        self._build_statusbar()
        self._style_tree()

    # ── top bar ──────────────────────────────────────────────────────────────

    def _build_topbar(self):
        bar = tk.Frame(self.root, bg=SURFACE, pady=0)
        bar.pack(fill="x")

        # left: logo
        left = tk.Frame(bar, bg=SURFACE)
        left.pack(side="left", padx=16, pady=10)
        tk.Label(left, text="⚔", font=("Segoe UI Emoji", 24),
                 fg=ACCENT, bg=SURFACE).pack(side="left")
        tk.Label(left, text="  Zoopy BW Sniper",
                 font=("Consolas", 17, "bold"), fg=TEXT, bg=SURFACE).pack(side="left")
        tk.Label(left, text="  ·  PikaNetwork",
                 font=("Consolas", 12), fg=DIM, bg=SURFACE).pack(side="left", pady=4)

        # right: live counters
        right = tk.Frame(bar, bg=SURFACE)
        right.pack(side="right", padx=20, pady=8)

        self._cnt_loaded  = self._counter_widget(right, "0", "loaded",   CYAN)
        self._cnt_pending = self._counter_widget(right, "0", "fetching", YELLOW)
        self._cnt_found   = self._counter_widget(right, "0", "with data", GREEN)

        # thin accent line at bottom of bar
        tk.Frame(self.root, bg=ACCENT, height=2).pack(fill="x")

    def _counter_widget(self, parent, val, label, color):
        f = tk.Frame(parent, bg=SURFACE, padx=12)
        f.pack(side="right")
        v = tk.Label(f, text=val, font=("Consolas", 24, "bold"), fg=color, bg=SURFACE)
        v.pack()
        tk.Label(f, text=label, font=("Consolas", 8), fg=DIM, bg=SURFACE).pack()
        return v

    # ── toolbar ──────────────────────────────────────────────────────────────

    def _build_toolbar(self):
        bar = tk.Frame(self.root, bg=SURFACE2, pady=8)
        bar.pack(fill="x", padx=0)

        left = tk.Frame(bar, bg=SURFACE2)
        left.pack(side="left", padx=14)

        # Start / Stop
        self._start_btn = _btn(left, "▶  Start Monitoring",
                               self._toggle_monitor, GREEN, width=20)
        self._start_btn.pack(side="left", padx=(0, 8))

        _btn(left, "✕ Clear", self._clear, RED, width=9
             ).pack(side="left", padx=(0, 8))

        _btn(left, "⬇ Export CSV", self._export_csv, ORANGE, width=12
             ).pack(side="left", padx=(0, 20))

        # Separator line
        tk.Frame(left, bg=BORDER, width=1, height=28).pack(side="left", padx=8)

        # Log path
        _label(left, "Log:", 9, DIM, SURFACE2).pack(side="left", padx=(8, 4))
        self._log_var = tk.StringVar(value=_default_log())
        _entry(left, self._log_var, width=40).pack(side="left", padx=(0, 4))
        _btn(left, "…", self._browse, SURFACE3, DIM, padx=8, pady=4, bold=False
             ).pack(side="left", padx=(0, 20))

        # right side — search, manual add, interval, mode
        right = tk.Frame(bar, bg=SURFACE2)
        right.pack(side="right", padx=14)

        # Interval
        _label(right, "Interval:", 9, DIM, SURFACE2).pack(side="left", padx=(0, 4))
        self._interval_var = tk.StringVar(value="total")
        self._mk_combo(right, self._interval_var,
                       ["total", "weekly", "monthly"], 9).pack(side="left", padx=(0, 14))

        # Mode
        _label(right, "Mode:", 9, DIM, SURFACE2).pack(side="left", padx=(0, 4))
        self._mode_var = tk.StringVar(value="ALL_MODES")
        self._mk_combo(right, self._mode_var,
                       ["ALL_MODES", "SOLO", "DOUBLES", "TRIPLES", "QUADS"],
                       11).pack(side="left", padx=(0, 20))

        # Manual fetch
        _label(right, "Add:", 9, DIM, SURFACE2).pack(side="left", padx=(0, 4))
        self._manual_var = tk.StringVar()
        me = _entry(right, self._manual_var, width=16)
        me.pack(side="left", padx=(0, 4))
        me.bind("<Return>", lambda _: self._manual_add())
        _btn(right, "Fetch", self._manual_add, ACCENT, WHITE, padx=10, pady=4
             ).pack(side="left", padx=(0, 14))

        # Search
        _label(right, "🔍", 10, DIM, SURFACE2).pack(side="left", padx=(0, 4))
        self._search_var = tk.StringVar()
        self._search_var.trace_add("write", lambda *_: self._apply_search())
        _entry(right, self._search_var, width=16).pack(side="left")

    def _mk_combo(self, parent, var, values, width):
        style = ttk.Style()
        style.configure("Dark.TCombobox",
                        fieldbackground=SURFACE3, background=SURFACE3,
                        foreground=TEXT, arrowcolor=ACCENT,
                        selectbackground=SURFACE3, selectforeground=TEXT)
        cb = ttk.Combobox(parent, textvariable=var, values=values,
                          width=width, state="readonly", style="Dark.TCombobox",
                          font=("Consolas", 9))
        return cb

    # ── nick panel ───────────────────────────────────────────────────────────

    def _build_nick_panel(self):
        """Dedicated panel for mapping nicked players to real usernames."""
        panel = tk.Frame(self.root, bg=SURFACE2, pady=10)
        panel.pack(fill="x", padx=0)

        # Left: title
        left = tk.Frame(panel, bg=SURFACE2)
        left.pack(side="left", padx=14)
        _label(left, "🎭 Map Nicked Player:", 10, CYAN, SURFACE2, bold=True).pack(side="left")

        # Center: display and inputs
        center = tk.Frame(panel, bg=SURFACE2)
        center.pack(side="left", padx=20, fill="x", expand=True)

        # Selected player display
        self._nick_display = tk.Label(center, text="(click a nicked player to select)",
                                       font=("Consolas", 10), fg=DIM, bg=SURFACE2)
        self._nick_display.pack(side="left", padx=(0, 20))

        # Real username input
        self._nick_var = tk.StringVar()
        ne = _entry(center, self._nick_var, width=20)
        ne.pack(side="left", padx=(0, 4))
        ne.bind("<Return>", lambda _: self._set_nickname())
        _label(center, "→", 12, TEXT, SURFACE2).pack(side="left", padx=8)

        # Set button
        _btn(center, "Set Nickname", self._set_nickname, GREEN, WHITE, padx=12, pady=6
             ).pack(side="left")

    # ── tree ─────────────────────────────────────────────────────────────────

    def _build_tree(self):
        frame = tk.Frame(self.root, bg=BG)
        frame.pack(fill="both", expand=True, padx=12, pady=(8, 0))

        # horizontal scrollbar
        hsb = ttk.Scrollbar(frame, orient="horizontal")
        hsb.pack(side="bottom", fill="x")

        vsb = ttk.Scrollbar(frame, orient="vertical")
        vsb.pack(side="right", fill="y")

        self.tree = ttk.Treeview(
            frame,
            columns=COL_IDS,
            show="headings",
            style="Sniper.Treeview",
            yscrollcommand=vsb.set,
            xscrollcommand=hsb.set,
        )
        vsb.config(command=self.tree.yview)
        hsb.config(command=self.tree.xview)

        for cid, disp, width, numeric in COLUMNS:
            anchor = "e" if numeric else ("w" if cid == "username" else "center")
            self.tree.heading(cid, text=disp,
                              command=lambda c=cid: self._sort_by(c))
            self.tree.column(cid, width=width, minwidth=45,
                             anchor=anchor, stretch=False)
        self.tree.column("username", stretch=True)

        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<Button-1>",    self._on_row_click)    # select row
        self.tree.bind("<Double-1>",    self._on_double_click)
        self.tree.bind("<Button-3>",    self._on_right_click)  # right-click menu

    def _style_tree(self):
        s = ttk.Style()
        s.theme_use("clam")
        s.configure("Sniper.Treeview",
                    background=SURFACE,
                    foreground=TEXT,
                    fieldbackground=SURFACE,
                    rowheight=26,
                    borderwidth=0,
                    relief="flat",
                    font=("Consolas", 10))
        s.configure("Sniper.Treeview.Heading",
                    background=SURFACE2,
                    foreground=CYAN,
                    font=("Consolas", 9, "bold"),
                    relief="flat",
                    borderwidth=0,
                    padding=(4, 6))
        s.map("Sniper.Treeview",
              background=[("selected", SURFACE3)],
              foreground=[("selected", WHITE)])
        s.map("Sniper.Treeview.Heading",
              background=[("active", BORDER)])

        # tier row colours
        self.tree.tag_configure("tier_mythic",    foreground="#ff2d78")
        self.tree.tag_configure("tier_godlike",   foreground=ORANGE)
        self.tree.tag_configure("tier_elite",     foreground=YELLOW)
        self.tree.tag_configure("tier_good",      foreground=GREEN)
        self.tree.tag_configure("tier_average",   foreground=CYAN)
        self.tree.tag_configure("tier_below",     foreground=DIM)
        self.tree.tag_configure(
            "tier_nf",
            foreground=WHITE,
            font=("Consolas", 10, "bold")
        )
        self.tree.tag_configure("tier_err",       foreground=RED)
        self.tree.tag_configure("good",
                                background="#1a1a2e",
                                foreground=RED,
                                font=("Consolas", 10, "bold"))

        # alternating row bg — achieved via two extra tags combined with tier
        # (tkinter only applies the LAST tag's foreground, so we only use one tag)

    # ── status bar ───────────────────────────────────────────────────────────

    def _build_statusbar(self):
        bar = tk.Frame(self.root, bg=SURFACE, pady=5)
        bar.pack(fill="x", side="bottom")

        # tier legend
        legend = tk.Frame(bar, bg=SURFACE)
        legend.pack(side="left", padx=14)
        for tname, floor, col in TIERS:
            lbl = "≥" + str(int(floor)) if floor > 0 else "<1"
            f = tk.Frame(legend, bg=SURFACE)
            f.pack(side="left", padx=6)
            tk.Label(f, text="●", font=("Consolas", 10, "bold"),
                     fg=col, bg=SURFACE).pack(side="left")
            tk.Label(f, text=f" FKDR {lbl}", font=("Consolas", 8),
                     fg=DIM, bg=SURFACE).pack(side="left")

        # live status text
        self._status_var = tk.StringVar(value="Ready  —  press ▶ Start Monitoring")
        tk.Label(bar, textvariable=self._status_var,
                 font=("Consolas", 9), fg=DIM, bg=SURFACE,
                 anchor="e").pack(side="right", padx=14)

    # ══════════════════════════════════════════════════════════════════════
    #  MONITORING
    # ══════════════════════════════════════════════════════════════════════

    def _toggle_monitor(self):
        if self.stop.is_set():
            log = self._log_var.get().strip()
            if not os.path.exists(log):
                self._status(f"✗ Log not found: {log}")
                return
            self.pool.set_params(self._interval_var.get(), self._mode_var.get())
            self.stop.clear()
            self._start_btn.config(text="■  Stop Monitoring",
                                   bg=RED, activebackground=RED)
            self._status("Monitoring…  waiting for players.")
            threading.Thread(
                target=tail_log,
                args=(log, self.pool, self.stop, self._status, self._handle_command),
                daemon=True
            ).start()
        else:
            self.stop.set()
            self._start_btn.config(text="▶  Start Monitoring",
                                   bg=GREEN, activebackground=GREEN)
            self._status("Monitoring stopped.")

    # ══════════════════════════════════════════════════════════════════════
    #  MANUAL ADD
    # ══════════════════════════════════════════════════════════════════════

    def _manual_add(self):
        name = self._manual_var.get().strip()
        self._manual_var.set("")
        if not name:
            return
        if not _RE_VALID.match(name):
            self._status(f"✗ '{name}' is not a valid Minecraft name.")
            return
        self.pool.set_params(self._interval_var.get(), self._mode_var.get())
        ok = self.pool.submit(name)
        if ok:
            self._status(f"Queued: {name}")
            self._refresh_counters()
        else:
            self._status(f"{name} already in session.")

    # ══════════════════════════════════════════════════════════════════════
    #  COMMAND HANDLER  (in-game chat commands like l!PlayerName)
    # ══════════════════════════════════════════════════════════════════════

    def _handle_command(self, target_username: str):
        """
        Handles in-game commands detected in chat (e.g., l!PlayerName).
        Looks up player stats and auto-copies to clipboard.
        """
        # Check if player is already in store
        if target_username in self._store:
            p = self._store[target_username]
            if p.found:
                stats_text = (
                    f"{p.username} "
                    f"[FKDR {p.fkdr}] "
                    f"[WLR {p.wlr}] "
                    f"[MAX WS {p.streak}] "
                    f"[FK {p.fk}]"
                )
                self.root.clipboard_clear()
                self.root.clipboard_append(stats_text)
                self._status(f"✓ Copied {target_username} stats from cache")
                return
        
        # Player not in store - fetch fresh stats
        self._status(f"⟳ Fetching {target_username} stats for command...")
        
        # Fetch in a daemon thread to avoid blocking
        def fetch_and_copy():
            try:
                bw = fetch_bw_stats(target_username, self._interval_var.get(), self._mode_var.get())
                prof = fetch_profile(target_username)
                p = Player(target_username, bw, prof)
                
                if p.found:
                    stats_text = (
                        f"{p.username} "
                        f"[FKDR {p.fkdr}] "
                        f"[WLR {p.wlr}] "
                        f"[MAX WS {p.streak}] "
                        f"[FK {p.fk}]"
                    )
                    self.root.clipboard_clear()
                    self.root.clipboard_append(stats_text)
                    self._status(f"✓ Copied {target_username} stats (fresh fetch)")
                else:
                    self._status(f"✗ No BedWars data found for {target_username}")
            except Exception as ex:
                self._status(f"✗ Error fetching {target_username}: {ex}")
        
        threading.Thread(target=fetch_and_copy, daemon=True).start()

    # ══════════════════════════════════════════════════════════════════════
    #  POLL LOOP  (runs on main thread every POLL_MS ms)
    # ══════════════════════════════════════════════════════════════════════

    def _schedule_poll(self):
        self._poll()
        # no separate after() call needed — _poll schedules itself

    def _poll(self):
        try:
            processed = 0
            while processed < 20:           # drain up to 20 per frame
                p: Player = self.out_q.get_nowait()
                self._ingest(p)
                processed += 1
        except queue.Empty:
            pass
        self._refresh_counters()
        self.root.after(POLL_MS, self._poll)

    # ══════════════════════════════════════════════════════════════════════
    #  DATA INGEST  (always on main thread via poll)
    # ══════════════════════════════════════════════════════════════════════

    def _ingest(self, p: Player):
        self._store[p.username] = p
        tag  = p.tier_tag()
        vals = list(p.row_values())
        
        # Apply nickname display if mapping exists
        vals = self._apply_nickname_to_row(tuple(vals), p.username)
        
        # If marked GOOD, update status column with ⭐ GOOD badge
        if p.username in self._good:
            vals[0] = "⭐ GOOD"
            tags = ("good",)
        else:
            tags = (tag,)
        
        vals = tuple(vals)

        # update existing row if present
        if p.username in self._iid:
            iid = self._iid[p.username]
            try:
                for cid, v in zip(COL_IDS, vals):
                    self.tree.set(iid, cid, v)
                self.tree.item(iid, tags=tags)
            except tk.TclError:
                del self._iid[p.username]   # stale iid — will re-insert below
            else:
                self._resort_keep_position(iid)
                return

        # new row — only if it passes current search filter
        if self._passes_search(p.username):
            iid = self.tree.insert("", "end", values=vals, tags=tags)
            self._iid[p.username] = iid

        self._full_resort()

    def _resort_keep_position(self, changed_iid: str):
        """Lightweight re-sort — only move the changed row if needed."""
        # For correctness just do a full resort; it's fast enough for <100 rows
        self._full_resort()

    def _full_resort(self):
        col = self._sort_col
        rev = self._sort_rev

        def sort_key(iid):
            display_name = self.tree.set(iid, "username")
            # Extract original username (before any [ nickname ] suffix)
            username = display_name.split(" [ ")[0] if " [ " in display_name else display_name
            player = self._store.get(username)

            # Put NF/Nicked players at the very top
            if player and not player.found:
                return (0, 0)

            # Everybody else
            v = self.tree.set(iid, col)

            try:
                num = float(v)
                return (1, -num if rev else num)
            except (ValueError, TypeError):
                return (1, 0)

        items = self.tree.get_children()
        if len(items) < 2:
            return

        sorted_items = sorted(items, key=sort_key)

        for idx, iid in enumerate(sorted_items):
            self.tree.move(iid, "", idx)

    # ══════════════════════════════════════════════════════════════════════
    #  SORT
    # ════════════════════════════════════

    def _sort_by(self, col_id: str):
        if self._sort_col == col_id:
            self._sort_rev = not self._sort_rev
        else:
            self._sort_col = col_id
            self._sort_rev = True
        # update heading arrows
        for cid, disp, _, _ in COLUMNS:
            arrow = ""
            if cid == self._sort_col:
                arrow = " ▼" if self._sort_rev else " ▲"
            self.tree.heading(cid, text=COL_NAMES[cid] + arrow)
        self._full_resort()

    # ══════════════════════════════════════════════════════════════════════
    #  SEARCH / FILTER
    # ══════════════════════════════════════════════════════════════════════

    def _passes_search(self, username: str) -> bool:
        q = self._search_var.get().strip().lower()
        return not q or q in username.lower()

    def _apply_search(self):
        """Rebuild visible rows from _store to match current search text."""
        # clear tree but keep _store intact
        for iid in list(self.tree.get_children()):
            self.tree.delete(iid)
        self._iid.clear()

        for username, p in self._store.items():
            if self._passes_search(username):
                tag  = p.tier_tag()
                vals = list(p.row_values())
                
                # If marked GOOD, update status column with ⭐ GOOD badge
                if username in self._good:
                    vals[0] = "⭐ GOOD"
                    tags = ("good",)
                else:
                    tags = (tag,)
                
                vals = tuple(vals)
                iid  = self.tree.insert("", "end", values=vals, tags=tags)
                self._iid[username] = iid

        self._full_resort()

    # ══════════════════════════════════════════════════════════════════════
    #  EVENTS
    # ══════════════════════════════════════════════════════════════════════

    def _on_row_click(self, event):
        """Update selected player display when clicking a nicked player."""
        iid = self.tree.identify_row(event.y)
        if not iid:
            return
        uname = self.tree.set(iid, "username")
        p = self._store.get(uname)
        if p and not p.found:  # Only for nicked players
            self._selected_player.set(uname)
            # Update display to show selected player
            display_text = uname
            if uname in self._nicknames:
                display_text += f" → {self._nicknames[uname]}"
            self._nick_display.config(text=display_text, fg=CYAN)
            self._nick_var.delete(0, tk.END)
            if uname in self._nicknames:
                self._nick_var.insert(0, self._nicknames[uname])

    def _on_double_click(self, event):
        iid = self.tree.identify_row(event.y)
        if not iid:
            return
        uname = self.tree.set(iid, "username")
        p = self._store.get(uname)
        if p:
            DetailWindow(self.root, p)

    def _on_right_click(self, event):
        iid = self.tree.identify_row(event.y)
        if not iid:
            return
        self.tree.selection_set(iid)
        uname = self.tree.set(iid, "username")
        menu = tk.Menu(self.root, tearoff=0,
                       bg=SURFACE2, fg=TEXT, activebackground=ACCENT,
                       activeforeground=WHITE, relief="flat", bd=0,
                       font=("Consolas", 10))
        menu.add_command(label=f"  Open {uname} stats page  ↗",
                         command=lambda: webbrowser.open(
                             f"https://stats.pika-network.net/player/{uname}#bedwars"))
        menu.add_command(label="  Copy username",
                         command=lambda: self._clipboard(uname))
        menu.add_separator()
        menu.add_command(label="  GOOD",
                         command=lambda: self._mark_good(uname))
        menu.add_command(label="  Re-fetch stats",
                         command=lambda: self._refetch(uname))
        menu.add_command(label="  Remove row",
                         command=lambda: self._remove_row(uname))
        menu.add_command(
            label="  Copy full stats",
            command=lambda: self._copy_full_stats(uname))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def _clipboard(self, text: str):
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self._status(f"Copied: {text}")

    def _copy_full_stats(self, username: str):
        p = self._store.get(username)
        if not p:
            return

        if not p.found:
            text = f"{p.username} [NICKED]"
        else:
            text = (
                f"{p.username} "
                f"[FKDR {p.fkdr}] "
                f"[WLR {p.wlr}] "
                f"[MAX WS {p.streak}] "
                f"[FK {p.fk}]"
            )

        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self._status(f"Copied stats: {username}") 

    def _refetch(self, username: str):
        # Remove from seen set so it can be re-submitted
        with self.pool._lock:
            self.pool._seen.discard(username)
            self._store.pop(username, None)
        # Remove from tree
        if username in self._iid:
            try:
                self.tree.delete(self._iid[username])
            except tk.TclError:
                pass
            del self._iid[username]
        self.pool.set_params(self._interval_var.get(), self._mode_var.get())
        self.pool.submit(username)
        self._status(f"Re-fetching {username}…")

    def _remove_row(self, username: str):
        if username in self._iid:
            try:
                self.tree.delete(self._iid[username])
            except tk.TclError:
                pass
            del self._iid[username]
        self._store.pop(username, None)
        self._refresh_counters()

    def _mark_good(self, username: str):
        if username in self._good:
            self._status(f"{username} is already marked GOOD.")
            return
        self._good.add(username)
        self._save_good_list()
        if username in self._iid:
            iid = self._iid[username]
            self.tree.set(iid, "status", "⭐ GOOD")
            self.tree.item(iid, tags=("good",))
        self._status(f"Marked {username} as GOOD.")

    # ══════════════════════════════════════════════════════════════════════
    #  CLEAR / EXPORT
    # ══════════════════════════════════════════════════════════════════════

    def _clear(self):
        for iid in self.tree.get_children():
            self.tree.delete(iid)
        self._store.clear()
        self._iid.clear()
        self.pool.reset()
        self._cnt_loaded.config(text="0")
        self._cnt_pending.config(text="0")
        self._cnt_found.config(text="0")
        self._status("Cleared.")

    # ══════════════════════════════════════════════════════════════════════
    #  GOOD LIST PERSISTENCE
    # ══════════════════════════════════════════════════════════════════════

    def _load_good_list(self):
        """Load GOOD marked usernames from JSON file."""
        try:
            if os.path.exists(GOOD_LIST_FILE):
                with open(GOOD_LIST_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, list):
                        self._good = set(data)
        except Exception as ex:
            print(f"Failed to load GOOD list: {ex}")

    def _save_good_list(self):
        """Save GOOD marked usernames to JSON file."""
        try:
            with open(GOOD_LIST_FILE, "w", encoding="utf-8") as f:
                json.dump(sorted(list(self._good)), f, indent=2, ensure_ascii=False)
        except Exception as ex:
            print(f"Failed to save GOOD list: {ex}")

    def _load_nicknames(self):
        """Load nicked player → real username mappings from JSON file."""
        try:
            if os.path.exists(NICKNAMES_FILE):
                with open(NICKNAMES_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, dict):
                        self._nicknames = data
        except Exception as ex:
            print(f"Failed to load nicknames: {ex}")

    def _save_nicknames(self):
        """Save nicked player → real username mappings to JSON file."""
        try:
            with open(NICKNAMES_FILE, "w", encoding="utf-8") as f:
                json.dump(self._nicknames, f, indent=2, ensure_ascii=False)
        except Exception as ex:
            print(f"Failed to save nicknames: {ex}")

    def _set_nickname(self):
        """Set real username for selected nicked player."""
        nicked = self._selected_player.get()
        real = self._nick_var.get().strip()
        if not nicked:
            self._status("Select a nicked player first.")
            return
        if not real:
            self._status("Enter real username.")
            return
        self._nicknames[nicked] = real
        self._save_nicknames()
        # Refresh display
        if nicked in self._iid:
            iid = self._iid[nicked]
            self.tree.item(iid, values=self._apply_nickname_to_row(self._store[nicked].row_values(), nicked))
        display_text = f"{nicked} → {real}"
        self._nick_display.config(text=display_text, fg=GREEN)
        self._status(f"Mapped {nicked} → {real}")
        self._nick_var.delete(0, tk.END)
        self._selected_player.set("")

    def _apply_nickname_to_row(self, row_vals: tuple, username: str) -> list:
        """Apply nickname display to row if mapping exists."""
        vals = list(row_vals)
        if username in self._nicknames:
            # Username column is at index 1
            vals[1] = f"{username} [ {self._nicknames[username]} ]"
        return vals

    def _export_csv(self):
        if not self._store:
            self._status("Nothing to export.")
            return

        # Export only rows currently visible in the table, in the table's
        # current filtered and sorted order.
        rows = []
        for iid in self.tree.get_children(""):
            display_name = self.tree.set(iid, "username")
            username = (
                display_name.split(" [ ")[0]
                if " [ " in display_name
                else display_name
            )
            player = self._store.get(username)
            if player is not None:
                rows.append(player)

        if not rows:
            self._status("No visible rows to export.")
            return

        path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
            initialfile=f"pika_bw_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
        )
        if not path:
            return

        try:
            with open(path, "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=list(Player.__slots__))
                w.writeheader()
                for p in rows:
                    w.writerow({k: getattr(p, k, "") for k in Player.__slots__})
            self._status(f"Exported {len(rows)} rows → {os.path.basename(path)}")
        except Exception as ex:
            self._status(f"Export failed: {ex}") 

    # ══════════════════════════════════════════════════════════════════════
    #  COUNTERS / STATUS
    # ══════════════════════════════════════════════════════════════════════

    def _refresh_counters(self):
        total   = len(self._store)
        with_bw = sum(1 for p in self._store.values() if p.found)
        pending = self.pool.pending()
        self._cnt_loaded.config(text=str(total))
        self._cnt_found.config(text=str(with_bw))
        self._cnt_pending.config(text=str(pending))

    def _status(self, msg: str):
        ts = datetime.now().strftime("%H:%M:%S")
        # always safe to call from worker thread — root.after routes to main thread
        self.root.after(0, lambda: self._status_var.set(f"{ts}  {msg}"))

    # ══════════════════════════════════════════════════════════════════════
    #  BROWSE
    # ══════════════════════════════════════════════════════════════════════

    def _browse(self):
        p = filedialog.askopenfilename(
            title="Select latest.log",
            filetypes=[("Log files", "*.log"), ("All files", "*.*")],
        )
        if p:
            self._log_var.set(p)


# ══════════════════════════════════════════════════════════════════════════════
#  ENTRY POINT
# ══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    root = tk.Tk()
    # High-DPI awareness on Windows
    if sys.platform == "win32":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    App(root)
    root.mainloop()
