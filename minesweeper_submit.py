#!/usr/bin/env python3
"""
minesweeper_submit.py – Score submitter for minesweeperonline.com

How the site works
------------------
The game is pure client-side JavaScript. When the player clicks the first
square, the browser generates a random session key and POSTs it to
start.php along with the square-type (1=corner, 2=edge, 3=center). On
winning, it POSTs to win.php with the key, player name, elapsed time (in
seconds), and leaderboard targeting info. The server trusts the client's
claimed time and stores the score directly.

Key format (from minesweeper.min.js `j()`):
    <3 random alphanum><4*(rand 25-249)+gameTypeId><4 random alphanum>
"""

import argparse
import random
import string
import sys
import time
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from typing import Optional

BASE_URL = "https://minesweeperonline.com"

GAMES = {
    "beginner":     {"id": 1, "rows": 9,  "cols": 9,  "mines": 10,  "max_submit": 10},
    "intermediate": {"id": 2, "rows": 16, "cols": 16, "mines": 40,  "max_submit": 50},
    "expert":       {"id": 3, "rows": 16, "cols": 30, "mines": 99,  "max_submit": 150},
}

# Thresholds from JS: A[Z][gameTypeId-1] – beating these earns "high score" status
# Indexed as [all-time, monthly, weekly, daily] for [beginner, intermediate, expert]
THRESHOLDS = {
    #            beginner  intermediate  expert
    "alltime":  [3,        17,           56],
    "monthly":  [2,        14,           52],
    "weekly":   [1,        13,           48],
    "daily":    [1,        10,           44],
}

INTERVALS = {"daily": 1, "weekly": 2, "monthly": 3, "alltime": 4}
INTERVAL_NAMES = {v: k for k, v in INTERVALS.items()}

CHARSET = string.ascii_letters + string.digits


# ---------------------------------------------------------------------------
# HTTP helpers
# ---------------------------------------------------------------------------

def _post(path: str, data: dict, dry_run: bool = False) -> str:
    url = BASE_URL + path
    if dry_run:
        print(f"  [dry-run] POST {url}  data={data}")
        return "0"
    payload = urllib.parse.urlencode(data).encode()
    headers = {
        "Content-Type": "application/x-www-form-urlencoded",
        "Referer": BASE_URL + "/",
        "User-Agent": "Mozilla/5.0 (compatible; minesweeper-submit/1.0)",
    }
    req = urllib.request.Request(url, data=payload, headers=headers)
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.read().decode().strip()


def _get(path: str) -> str:
    url = BASE_URL + path
    headers = {
        "Referer": BASE_URL + "/",
        "User-Agent": "Mozilla/5.0 (compatible; minesweeper-submit/1.0)",
    }
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.read().decode()


# ---------------------------------------------------------------------------
# Key generation (mirrors JS `j()`)
# ---------------------------------------------------------------------------

def gen_key(game_id: int) -> str:
    prefix = "".join(random.choice(CHARSET) for _ in range(3))
    middle = 4 * (random.randint(25, 249)) + game_id
    suffix = "".join(random.choice(CHARSET) for _ in range(4))
    return f"{prefix}{middle}{suffix}"


# ---------------------------------------------------------------------------
# Leaderboard fetching / parsing
# ---------------------------------------------------------------------------

class _ScoreParser(HTMLParser):
    """Pull (name, time) pairs out of scores-panes.php HTML."""

    def __init__(self):
        super().__init__()
        self._scores: list[tuple[str, int]] = []   # per-column accumulator
        self._columns: list[list[tuple[str, int]]] = []
        self._in_name = False
        self._in_time = False
        self._pending_name: Optional[str] = None
        self._col_scores: list[tuple[str, int]] = []
        self._in_td = False

    def handle_starttag(self, tag, attrs):
        attrs_dict = dict(attrs)
        if tag == "td":
            self._in_td = True
            self._col_scores = []
        elif tag == "span" and self._in_td:
            pass
        elif tag == "div" and self._in_td:
            cls = attrs_dict.get("class", "")
            if "scores-name" in cls:
                self._in_name = True
            elif "scores-time" in cls:
                self._in_time = True

    def handle_endtag(self, tag):
        if tag == "td" and self._in_td:
            self._columns.append(list(self._col_scores))
            self._in_td = False

    def handle_data(self, data):
        data = data.strip()
        if not data:
            return
        if self._in_name:
            self._pending_name = data
            self._in_name = False
        elif self._in_time:
            if self._pending_name is not None:
                try:
                    self._col_scores.append((self._pending_name, int(data)))
                except ValueError:
                    pass
                self._pending_name = None
            self._in_time = False


def fetch_scores(interval: int) -> dict[str, list[tuple[str, int]]]:
    """Return {game_name: [(name, time), ...]} for the given interval id."""
    html = _get(f"/scores-panes.php?interval={interval}&r={random.random():.6f}")
    parser = _ScoreParser()
    parser.feed(html)
    # scores-panes.php always returns columns in order: expert, intermediate, beginner
    cols = parser._columns
    result = {}
    if len(cols) >= 1:
        result["expert"] = cols[0]
    if len(cols) >= 2:
        result["intermediate"] = cols[1]
    if len(cols) >= 3:
        result["beginner"] = cols[2]
    return result


def print_leaderboard(interval_name: str):
    interval_id = INTERVALS[interval_name]
    scores = fetch_scores(interval_id)
    width = 18
    header = f"{'#':<4}{'beginner':<{width}}{'intermediate':<{width}}{'expert':<{width}}"
    print(f"\n── {interval_name.upper()} leaderboard ──")
    print(header)
    print("─" * len(header))
    max_rows = max((len(v) for v in scores.values()), default=0)
    for i in range(max_rows):
        row = f"{i+1:<4}"
        for game in ("beginner", "intermediate", "expert"):
            entries = scores.get(game, [])
            if i < len(entries):
                name, t = entries[i]
                cell = f"{name} ({t}s)"
            else:
                cell = ""
            row += f"{cell:<{width}}"
        print(row)


def best_time_for_rank(game: str, interval: int, target_rank: int) -> int:
    """Return the time (seconds) needed to reach target_rank on the leaderboard."""
    scores = fetch_scores(interval)
    entries = scores.get(game, [])
    if target_rank > len(entries):
        # Fewer entries than target rank → any time gets in; use max_submit
        return GAMES[game]["max_submit"]
    # Beat the entry at target_rank (1-indexed) by 1 second
    _, current_time = entries[target_rank - 1]
    return max(1, current_time - 1)


# ---------------------------------------------------------------------------
# Determine interval + high-score flag from a time value (mirrors JS `J()`)
# ---------------------------------------------------------------------------

def pick_interval_and_h(game: str, game_seconds: int) -> tuple[int, int]:
    """Return (interval_id, h) as the JS would pick them."""
    game_id = GAMES[game]["id"]
    idx = game_id - 1  # 0=beginner,1=intermediate,2=expert
    # Check strictest → most lenient (matches JS loop Z=3..0)
    for z, interval_name in enumerate(("alltime", "weekly", "monthly", "daily")):
        threshold = THRESHOLDS[interval_name][idx]
        if game_seconds <= threshold:
            # JS: H(Z+1, true) where Z is reverse order
            # z=0→alltime→4, z=1→weekly→2, z=2→monthly→3, z=3→daily→1
            i_map = {0: 4, 1: 2, 2: 3, 3: 1}
            return i_map[z], 1
    # No high-score threshold met; submit to daily if within range
    return 1, 0


# ---------------------------------------------------------------------------
# Core submission
# ---------------------------------------------------------------------------

def submit_score(
    name: str,
    game: str,
    game_seconds: int,
    interval: Optional[int],
    h: Optional[int],
    dry_run: bool,
    verbose: bool,
) -> bool:
    """Submit one score. Returns True on success."""
    game_cfg = GAMES[game]
    game_id = game_cfg["id"]

    if interval is None or h is None:
        auto_interval, auto_h = pick_interval_and_h(game, game_seconds)
        interval = interval if interval is not None else auto_interval
        h = h if h is not None else auto_h

    key = gen_key(game_id)

    if verbose:
        print(f"  key={key}  game={game}  time={game_seconds}s  "
              f"interval={INTERVAL_NAMES[interval]}  h={h}  name={name!r}")

    # 1. Register game start (corner square → s=1)
    start_resp = _post("/start.php", {"key": key, "s": 1}, dry_run=dry_run)
    if verbose:
        print(f"  start.php → {start_resp!r}")

    # 2. Wait the claimed time so server-side elapsed check (if any) passes
    if not dry_run:
        time.sleep(game_seconds)

    # 3. Submit the win (s=1 = 1 second spent on name prompt)
    win_resp = _post("/win.php", {
        "key": key,
        "name": name,
        "time": game_seconds,
        "s": 1,
        "i": interval,
        "h": h,
    }, dry_run=dry_run)
    if verbose:
        print(f"  win.php   → {win_resp!r}")

    return win_resp in ("0", "1")


# ---------------------------------------------------------------------------
# Verification
# ---------------------------------------------------------------------------

def verify_submission(name: str, game: str, game_seconds: int, interval: int) -> bool:
    """Return True if name/time appears in the leaderboard."""
    scores = fetch_scores(interval)
    entries = scores.get(game, [])
    return any(n == name and t == game_seconds for n, t in entries)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="minesweeper_submit.py",
        description="Submit scores to minesweeperonline.com leaderboards.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Submit 'coco' to beginner daily with auto-chosen 1-second time
  python minesweeper_submit.py --name coco --game beginner --time 1

  # Target rank 3 on intermediate weekly automatically
  python minesweeper_submit.py --name bob --game intermediate \\
      --interval weekly --target-rank 3

  # Submit 5 times with 2 s delay between each (fills leaderboard)
  python minesweeper_submit.py --name coco --game beginner --time 1 \\
      --count 5 --delay 2

  # Show all leaderboards without submitting
  python minesweeper_submit.py --show

  # Dry run – print what would be posted without hitting the server
  python minesweeper_submit.py --name coco --game beginner --time 3 --dry-run
""",
    )

    p.add_argument("--name", default="anonymous",
                   help="Name to appear on the leaderboard (max 25 chars, default: anonymous)")
    p.add_argument("--game", choices=list(GAMES), default="beginner",
                   help="Game difficulty (default: beginner)")
    p.add_argument("--time", type=int, default=None, metavar="SECS",
                   help="Claimed game time in seconds. If omitted, uses --target-rank "
                        "or falls back to 1.")
    p.add_argument("--interval", choices=list(INTERVALS), default=None,
                   help="Leaderboard interval to target. Auto-detected from --time if "
                        "omitted.")
    p.add_argument("--count", type=int, default=1, metavar="N",
                   help="Number of submissions (default: 1)")
    p.add_argument("--delay", type=float, default=0.5, metavar="SECS",
                   help="Seconds to wait between multiple submissions (default: 0.5)")
    p.add_argument("--target-rank", type=int, default=None, metavar="N",
                   help="Auto-pick a time to reach rank N on the chosen leaderboard")
    p.add_argument("--show", action="store_true",
                   help="Display current leaderboards and exit")
    p.add_argument("--show-interval", choices=list(INTERVALS), default=None,
                   metavar="INTERVAL",
                   help="Interval to show with --show (default: all)")
    p.add_argument("--verify", action="store_true",
                   help="Check leaderboard after submitting to confirm entry appeared")
    p.add_argument("--dry-run", action="store_true",
                   help="Print HTTP requests without sending them")
    p.add_argument("--verbose", action="store_true",
                   help="Show detailed request/response info")
    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)

    # ── show leaderboards ──────────────────────────────────────────────────
    if args.show:
        intervals = [args.show_interval] if args.show_interval else list(INTERVALS)
        for iv in intervals:
            print_leaderboard(iv)
        print()
        return

    # ── resolve game time ──────────────────────────────────────────────────
    interval_id = INTERVALS[args.interval] if args.interval else None

    if args.target_rank is not None:
        if interval_id is None:
            interval_id = 1  # default to daily for target-rank
        game_seconds = best_time_for_rank(args.game, interval_id, args.target_rank)
        print(f"Target rank {args.target_rank} on {INTERVAL_NAMES[interval_id]} "
              f"{args.game} → using time={game_seconds}s")
    elif args.time is not None:
        game_seconds = args.time
    else:
        game_seconds = 1  # safe default; qualifies for all-time high score

    name = args.name.strip()[:25]
    if not name:
        parser.error("--name cannot be blank")

    max_submit = GAMES[args.game]["max_submit"]
    if game_seconds > max_submit and not args.dry_run:
        print(f"Warning: time={game_seconds}s exceeds the {args.game} daily submission "
              f"threshold ({max_submit}s). The score will NOT appear on the leaderboard.",
              file=sys.stderr)

    # ── submit ─────────────────────────────────────────────────────────────
    for i in range(args.count):
        if args.count > 1:
            print(f"[{i+1}/{args.count}] Submitting {name!r} | {args.game} | {game_seconds}s …")
        else:
            print(f"Submitting {name!r} | {args.game} | {game_seconds}s …")

        ok = submit_score(
            name=name,
            game=args.game,
            game_seconds=game_seconds,
            interval=interval_id,
            h=None,
            dry_run=args.dry_run,
            verbose=args.verbose,
        )

        status = "✓ accepted" if ok else "✗ rejected"
        print(f"  {status}")

        if i < args.count - 1:
            time.sleep(args.delay)

    # ── verify ─────────────────────────────────────────────────────────────
    if args.verify and not args.dry_run:
        check_interval = interval_id or pick_interval_and_h(args.game, game_seconds)[0]
        print(f"\nVerifying on {INTERVAL_NAMES[check_interval]} leaderboard …")
        time.sleep(1)  # brief pause for server to commit
        found = verify_submission(name, args.game, game_seconds, check_interval)
        if found:
            print(f"  ✓ '{name}' ({game_seconds}s) found in top-10 {args.game} "
                  f"{INTERVAL_NAMES[check_interval]} leaderboard!")
        else:
            print(f"  ✗ '{name}' not visible in top-10 (may be outside top-10 or "
                  f"try --interval alltime)")

    # ── auto-show leaderboard after submit ────────────────────────────────
    if not args.dry_run and args.count >= 1:
        check_interval = interval_id or pick_interval_and_h(args.game, game_seconds)[0]
        print()
        print_leaderboard(INTERVAL_NAMES[check_interval])
        print()


if __name__ == "__main__":
    main()
