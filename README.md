# minesweeper-submit

A command-line score submitter for [minesweeperonline.com](https://minesweeperonline.com).

---

## How the site works

The game is entirely client-side JavaScript. There is no server-side validation of actual play:

1. When the player clicks the first square, the browser generates a random **session key** (format: `<3 random alphanum><4*(rand 25–249) + gameTypeId><4 random alphanum>`) and POSTs it to `start.php` together with the square type (1 = corner, 2 = edge, 3 = centre).
2. On winning, the browser POSTs to `win.php` with:
   - `key` – the same session key
   - `name` – player name (max 25 chars)
   - `time` – claimed elapsed time in seconds (client-controlled)
   - `s` – seconds spent typing the name
   - `i` – leaderboard interval (1 = daily, 2 = weekly, 3 = monthly, 4 = all-time)
   - `h` – `1` if beating a high-score threshold, `0` otherwise
3. The server stores the score and displays the top-10 per difficulty per interval.

The **leaderboard thresholds** baked into the JS that trigger "high score!" prompts:

| Interval | Beginner | Intermediate | Expert |
|----------|----------|--------------|--------|
| Daily    | ≤ 3 s    | ≤ 17 s       | ≤ 56 s |
| Weekly   | ≤ 2 s    | ≤ 14 s       | ≤ 52 s |
| Monthly  | ≤ 1 s    | ≤ 13 s       | ≤ 48 s |
| All-time | ≤ 1 s    | ≤ 10 s       | ≤ 44 s |

Scores above the daily threshold but within the cap (beginner ≤ 10 s, intermediate ≤ 50 s, expert ≤ 150 s) are still submitted to the daily board without the high-score flag.

---

## Requirements

Python 3.9+ – no third-party dependencies.

---

## Usage

```
python minesweeper_submit.py [OPTIONS]
```

### Options

| Flag | Default | Description |
|------|---------|-------------|
| `--name NAME` | `anonymous` | Name on the leaderboard (max 25 chars) |
| `--game {beginner,intermediate,expert}` | `beginner` | Difficulty |
| `--time SECS` | `1` | Claimed game time in seconds |
| `--interval {daily,weekly,monthly,alltime}` | auto | Target leaderboard interval (auto-detected from `--time` if omitted) |
| `--count N` | `1` | Number of submissions |
| `--delay SECS` | `0.5` | Wait between multiple submissions |
| `--target-rank N` | – | Auto-pick a time that beats rank N on the leaderboard |
| `--show` | – | Print current leaderboards and exit |
| `--show-interval INTERVAL` | all | Interval to show with `--show` |
| `--verify` | – | Re-fetch the leaderboard after submitting to confirm the entry appeared |
| `--dry-run` | – | Print the HTTP requests that *would* be sent without actually sending them |
| `--verbose` | – | Show key, interval, and request/response details |

---

## Examples

```bash
# Submit 'coco' to beginner with a 1-second time (all-time high score)
python minesweeper_submit.py --name coco --game beginner --time 1

# Auto-pick a time to reach rank 3 on the intermediate weekly leaderboard
python minesweeper_submit.py --name bob --game intermediate \
    --interval weekly --target-rank 3

# Flood the beginner daily top-10 with 10 entries, 1 s apart
python minesweeper_submit.py --name coco --game beginner --time 1 \
    --count 10 --delay 1

# Show all leaderboards
python minesweeper_submit.py --show

# Show only the all-time leaderboard
python minesweeper_submit.py --show --show-interval alltime

# Submit and verify it appeared on the leaderboard
python minesweeper_submit.py --name coco --game beginner --time 1 --verify

# Dry run – see exactly what would be posted
python minesweeper_submit.py --name coco --game expert --time 44 \
    --interval alltime --dry-run --verbose
```

---

## How auto-interval detection works

When `--interval` is not specified, the script picks the strictest interval whose threshold the claimed time beats (mirroring the JS `J()` function). If no threshold is met, it falls back to the daily board (provided the time is within the submission cap).

| claimed time (beginner) | selected interval | h flag |
|-------------------------|-------------------|--------|
| 1 s | all-time | 1 |
| 2 s | weekly | 1 |
| 3 s | daily | 1 |
| 4 – 10 s | daily | 0 |
| > 10 s | *(not submitted)* | – |
