# Dashboard, ticker and moving skyline

![The dashboard at golden hour: weather, AI usage, scores, two news cards, stocks and sample bets on frosted-glass cards](media/dashboard.jpg)

*The launcher's real screen with made-up sample data, placed over the skyline video. [Download the clip](media/showcase.mp4?raw=true).*

**Setting it up, in order:**

1. Install the launcher once with the [README steps](../README.md#install), so you know sideloading works.
2. Pick an always-on computer for the relay and [fill in `.env`](#secrets-live-in-env).
3. [Run the relay](#run-the-relay).
4. Run `python3 scripts/build_zip.py` again and install the new zip. It now knows where the relay is.
5. Optional: [make the skyline video](#the-skyline-video), [connect Polymarket](#connect-polymarket-us), or [send AI usage from another PC](#ai-usage-when-the-relay-runs-on-another-machine).

## On the TV

**Home** is your apps over a moving Chicago skyline that follows the real weather: sun, cloud, rain, snow, fog or storms, by day, at golden hour or at night.

**The dashboard** is for when nothing is playing. It fills the screen with frosted-glass cards:

- Weather in your configured city: now, today's high and low, and the next few hours
- AI usage: how much of your Claude and Codex plans is left (5 hours and week), plus tokens and cost for Claude Code, Codex and others
- Live scores and upcoming games, configured teams first
- Two news cards that rotate market, AI, tech, sports, local, world and Hacker News stories, with pictures, or [your own to-dos and AI agents](dashboard-feed.md) if you set that up. Your own feed can also [move the cards around](dashboard-feed.md#choose-what-goes-where) or leave some out
- Stocks with the day's chart, taking turns with crypto and the Fear & Greed index
- Polymarket: your open bets, taking turns with live NFL, NBA, NHL and crypto odds
- Small lights in the header for Claude, OpenAI and GitHub outages

| To do this | Press |
|---|---|
| Open the dashboard | **Play**, or **Up** to the top bar and **OK** on Dashboard. It also opens by itself after 2 minutes idle on Home |
| Close it | **Back** or **Play** |
| Open Settings | **Up** to the top bar, then **OK** on Settings |
| Skip to the next ticker story | **Instant replay** on Home |
| Set a sleep timer, change the picture | **\*** opens the TV's own menu. Roku TVs keep that button for themselves while a video plays, and the skyline is a video |

In **Settings** you can stop the dashboard from opening by itself, and choose how the small ticker on Home looks (**Bottom**, **Side** or **Off**) and which feeds it shows. The launcher remembers your choices.

To leave the dashboard up all day, two TV settings matter. **Settings > Network > Bandwidth saver** stops video after 4 hours without the remote, and **Settings > System > Power > Auto power savings** can turn the TV off. Wording varies by model.

**Why it works this way:** Roku only lets an app draw over video it plays itself, so all of this lives inside CleanYourRoku. Netflix, YouTube and other apps run on their own screens.

## Feed relay

A small relay on any always-on computer at home (a spare laptop is ideal) fetches the feeds, makes the pictures small enough for the TV, and streams the skyline video. The Roku fetches the weather itself from Open-Meteo, so if the relay is off you still get your apps, the weather and a still picture of the city.

| Feed | Source | Refresh |
|---|---|---|
| AI usage | Claude and Codex allowance (5-hour and weekly) as last checked by T3 Code; tokens and cost per provider today, last 7 days and 30-day cost. Claude Code and Codex are read straight from their session logs and priced with [LiteLLM's price list](https://github.com/BerriAI/litellm) (the same one T3 Code uses); OpenCode and Antigravity come from T3 Code's usage records | 1 min |
| Stocks | Yahoo Finance (quotes may be delayed) | 2 min |
| Crypto | Coinbase Exchange, 24h change | 90 s |
| Fear & Greed | alternative.me | 30 min |
| Scores | ESPN's public scoreboard: NFL, NBA, NHL, plus selected college teams | 1 min * |
| Live odds | polymarket.com: the busiest events in each category, at their current order-book price. The US exchange trades separately, so its odds can differ by a point or two | 1 min *; new events every 5 min |
| My Polymarket | Polymarket US API with your key, or Polymarket Data API v2 for a polymarket.com wallet; read-only | 1 min * |
| Market news | CNBC, and Yahoo Finance stories about the stocks you picked | 5 min |
| AI news | TechCrunch AI | 10 min |
| Tech news | The Verge, Ars Technica, CNBC Tech | 10 min |
| Sports news | ESPN | 10 min |
| World / Local | NPR / configured RSS, Block Club Chicago or Google News | 5 min / 10 min |
| Hacker News | Front page | 10 min * |
| Service status | Claude, OpenAI and GitHub status pages | 5 min |

\* Paused while the TV isn't asking for data, unless [a web dashboard](#show-the-same-feeds-on-a-web-page) is.

Each feed updates on its own, so a slow or broken site doesn't hold up the others. If one stops working, its last numbers stay for a few refreshes and then disappear instead of passing for live ones. Cards that mix several news sources take an even share from each and put the newest stories first. Stock prices stop at the close; the time on the card is the last trade.

The relay also makes a small picture for the first five stories in each news feed and deletes it after four days. Story links come from other people's websites, so it never follows one to an address on your home network.

### Run the relay

It needs Python 3.11 or later and `pip3 install pillow cryptography tzdata`:

```bash
python3 scripts/live_panel.py --config build/live-panel.local.json
```

That file holds optional [preferences](#preferences). The relay runs without it.

See [apps and location](../README.md#apps-and-location) and [dashboard music](../README.md#dashboard-music) for optional settings. Copy `scripts/`, your `.env`, `build/live-panel.local.json`, optional `config.local.json` and `music.local.json`, and `build/video/` to the computer that will run it. Then make it start by itself. On Windows, use Task Scheduler: run `pythonw.exe` with the command above **at startup**, **whether the user is logged on or not**, and restart on failure. Started that way it writes to `build/live-panel.log`. If the relay won't start, look there first: a mistake in `.env` or `config.local.json` shows up on the last line.

- **Reserve the addresses.** In your router, give the relay computer and the Roku fixed addresses. If either changes, the TV can't find the relay.
- **Open one port, for one device.** Add a firewall rule for the relay's port (8769) that only allows the Roku's address, plus the Tailscale address of a PC that [sends AI usage](#ai-usage-when-the-relay-runs-on-another-machine). The relay also refuses anyone but the Roku, its own computer and your Tailscale network, and every request needs the token.

### Show the same feeds on a web page

Optional. A web app of your own can show the relay's feeds too, by reading `/panel/<YOUR_TOKEN>` from its server. Normally the feeds marked \* above pause two minutes after the TV stops asking, then drop out of the reply. To keep them going while someone has your page open, ask like this at least once a minute:

```
GET http://127.0.0.1:8769/panel/<YOUR_TOKEN>?viewer=dashboard
```

- **It only counts from the relay's own computer, through `127.0.0.1`.** From anywhere else, including that computer's own network or Tailscale address, you get the normal reply and the feeds still pause. So run the web app on the relay computer and point it at the local address.
- **The relay has to listen there.** Set `LIVE_PANEL_BIND=0.0.0.0` in its `.env`. Without it, the relay only answers on `LIVE_PANEL_HOST`. Keep the firewall rule above.
- **Only ask while the page is open,** so the feeds can rest when nobody is looking.
- It only keeps those feeds fresh. The reply is the same, and the TV, the music and its order aren't touched.

**Keep the token on the server.** It also opens the pictures, video and music, and lets that computer send AI usage, so never put it in the page itself. The reply includes your bets, balance and AI spending, so put the page behind a sign-in.

### The skyline video

Roku can't blur what's behind a card, so the frosted glass is baked into the video: each scene comes in a Home version and a dashboard version. `scripts/make_skyline.py` renders them from a folder of clips (about 700 MB for all 28) into `build/video/`, which git ignores. It needs `pip3 install numpy opencv-python` and ffmpeg.

The clips aren't in this repo. Download them from the links in [CREDITS.md](../CREDITS.md) and save them in one folder under these names:

| Save as | Clip |
|---|---|
| `every.webm` | Every Angle of Downtown Chicago Captured by Drone! |
| `bird.webm` | Chicago Birdview |
| `daynight.webm` | Chicago Day and Night |
| `night4k.webm` | Aerial views at night of Downtown Chicago |
| `sunrise4k.webm` | Aerial views at sunrise of Chicago |
| `1773.mp4`, `46192.mp4` | The two Mixkit clips |

```bash
python3 scripts/make_skyline.py --source <folder of clips>
```

Add `--preview` to get a few stills per scene first. If you move a card in `components/HomeScene.xml` or `components/Dashboard.xml`, change the matching box in the script and render again.

A loop is about a minute long. Roku players stop with an error when a playlist jumps back to its start, so `scripts/sky_loop.py` moves the clocks inside the video forward on each pass. The TV sees one 12-hour film. Without any videos, the launcher shows a still picture with rain, snow or fog drawn on top.

When you configure [dashboard music](../README.md#dashboard-music), the relay also prepares a 48 kHz AAC soundtrack. Each dashboard scene pairs its existing video with that soundtrack in one HLS playlist. The two run independently, so a new song can start mid-flight. The relay picks the order of the tracks and moves the clocks inside each one so they play as a single stream. Home always uses the silent video. No new skyline render is needed.

To see a scene without waiting for the weather, open `http://<ROKU_IP>:8060/launch/dev?weather=snow&day=0` as a POST request (for example `curl -d "" "..."`).

### Secrets live in `.env`

Every secret and local address comes from environment variables. Copy `.env.example` to `.env` at the top of the repo and fill it in; git ignores `.env`, so it never reaches a commit or a fork. A real Windows environment variable with the same name wins over the file.

| Variable | What it is |
|---|---|
| `ROKU_IP`, `LIVE_PANEL_HOST`, `LIVE_PANEL_PORT` | Your Roku's address, and the address and port the TV uses to reach the relay |
| `LIVE_PANEL_BIND` | Optional. The address the relay listens on, if it isn't `LIVE_PANEL_HOST`. `0.0.0.0` also answers on Tailscale |
| `ROKU_LAUNCH_ON_WAKE` | Optional. `1` [opens the launcher when the TV turns on](#open-cleanyourroku-when-the-tv-turns-on) |
| `ROKU_LAUNCH_ON_HOME` | Optional. `1` [opens the launcher whenever Roku Home appears](#open-cleanyourroku-when-you-press-home), including when the TV turns on |
| `AI_USAGE` | Set to `push` when another PC sends the AI numbers (below) |
| `PANEL_TIMEZONE` | Time zone for times and "today". Overrides the configured location. Default `America/Chicago` |
| `LIVE_PANEL_TOKEN` | 48 random hex characters; the Roku must send it to get any data |
| `DASHBOARD_FEED_URL`, `DASHBOARD_FEED_KEY` | Optional. [Your own feed](dashboard-feed.md) for the two news cards. Only needed where you build the app |
| `POLYMARKET_KEY_ID`, `POLYMARKET_SECRET_KEY` | Polymarket US key (written by `scripts/polymarket_us.py`) |
| `POLYMARKET_WALLET` | A polymarket.com wallet address, if you use that site instead |

**Before you post a photo of your own TV:** the dashboard shows your bets, your balance and what you spend on AI. The built zip also holds the relay's address and token, and those of your own feed if you set one. Keep both to yourself. If a key ever does get out, replace it: revoke a Polymarket key at polymarket.us/developer, or put a new `LIVE_PANEL_TOKEN` in every `.env`, restart the relay and install a new zip.

### Preferences

Non-secret preferences go in `build/live-panel.local.json` (git-ignored too). The relay re-reads it on every pass, so edits apply without a restart. Optional keys:

```json
{
  "stocks": ["SPY", "QQQ", "NVDA", "AAPL", "TSLA", "MSFT", "META", "GOOGL"],
  "crypto": ["BTC", "ETH", "SOL"],
  "polymarket": ["nfl", "nba", "nhl", "crypto"],
  "polymarketWallet": "0x...",
  "scores": ["nfl", "nba", "nhl", "cbb"]
}
```

`stocks` takes up to 12 symbols; the dashboard card shows the first 8. `scores` picks the leagues: `nfl`, `nba`, `nhl`, `mlb`, `cbb` (men's college basketball) and `cfb` (college football). College games only show when a selected team plays. `polymarket` takes Polymarket category slugs (for example `nfl`, `nba`, `nhl`, `mlb`, `cfb`, `crypto`, `bitcoin`). `polymarketWallet` (or `POLYMARKET_WALLET` in `.env`) is the address in your polymarket.com profile menu. The relay only reads public position data for it: no keys, no trading. Leave it out and the card shows only live odds. On polymarket.us instead? See [Connect Polymarket US](#connect-polymarket-us).

Build the app with `python3 scripts/build_zip.py`. It copies the relay's address and token, and [your own feed's](dashboard-feed.md), from `.env` into the zip only, so keep the zip local too.

### Where the Claude and Codex rings come from

Claude Code doesn't write its plan limits to its logs, so both plans are read from [T3 Code](https://t3.codes)'s cache in `~/.t3/caches`, which it refreshes every few minutes while it's open. No login token is read or sent. Without T3 Code you still get the Codex rings, from the Codex CLI or its logs, but not Claude's. If T3 Code hasn't checked for a day, its numbers are left out.

### AI usage when the relay runs on another machine

The usage numbers come from the session logs on the PC you code on (`~/.claude/projects`, `~/.codex/sessions`). If the relay runs somewhere else, such as a laptop or a VM, run the collector on the coding PC so it sends the numbers over every minute:

```
python3 scripts/ai_usage.py --push http://<RELAY_IP>:8769
```

It runs until you stop it, so start it at sign-in with Task Scheduler. It uses the same `LIVE_PANEL_TOKEN` from that PC's `.env`, and the relay only accepts it from its own computer or your Tailscale network, so use the relay's Tailscale address. Set `AI_USAGE=push` in the relay's `.env` so it never counts its own logs. `python3 scripts/ai_usage.py` on its own prints the numbers, which is a quick check. Older Codex sessions are compressed; reading them needs Python 3.14, or `pip install zstandard` on older versions.

**Adding a card later:** for to-dos and agents, use [your own feed](dashboard-feed.md), which needs no code. For anything else, add a fetcher in `scripts/live_panel.py`. Then, in `components/Dashboard.xml`, give the card its content in `dbPlan()` and a drawer in `dbDraw()`, and in `components/DashboardFeed.brs` a name in `dfLayout()`. To show it without a feed, put that name in one of the seven places in `dfUsualLayout()`.

## Connect Polymarket US

The Polymarket card works with either Polymarket:

- **polymarket.com:** add `polymarketWallet` (above). Positions there are public, so no key is needed.
- **polymarket.us** (the US exchange): profiles there can't be looked up publicly, so the relay needs your own API key.

1. In the Polymarket US app, finish identity verification, then go to [polymarket.us/developer](https://polymarket.us/developer) and sign in the same way as in the app. Create a key. The Secret Key is shown only once.
2. On the computer that runs the relay:

   ```bash
   pip3 install cryptography
   python3 scripts/polymarket_us.py
   ```

   Type the Key ID, then paste the Secret Key (it isn't shown as you type). The script checks the key with Polymarket and saves it to `.env` as `POLYMARKET_KEY_ID` and `POLYMARKET_SECRET_KEY`. You can also put them in `.env` yourself and run the script to check them.
3. Within a minute, the dashboard shows your portfolio total and open positions.

**Two ways to value a bet:** as in the app, the total counts your positions at their last traded price, while each bet shows what you'd get by cashing out now: your shares sold to the buyers waiting in the order book, minus the fee. In a quiet market that can be much less, so the bets won't add up to the total. Polymarket's API doesn't say which fee rate your account pays, so the relay uses the standard 0.0695 (`TAKER_FEE` in `scripts/polymarket_us.py`).

**Why it's built this way:** a Polymarket US key can place trades, and Polymarket doesn't offer a read-only key. So the key stays on the relay computer and never goes to the TV. The relay only sends read requests (positions, balances and public prices). Don't share `.env`. To disconnect, run the script with `--disconnect`, then revoke the key at polymarket.us/developer.

## Open CleanYourRoku when the TV turns on

Set `ROKU_LAUNCH_ON_WAKE=1` in the relay computer's `.env` and restart the relay. Keep that computer awake and allow [network control](faq.md#i-get-a-403-error) on the Roku.

The relay checks the TV's power every two seconds. After standby or at least 30 seconds offline, it waits up to 25 seconds for Roku Home and opens the launcher once, so Roku Home may appear briefly. Going Home yourself leaves you there. A network outage can also trigger this if the TV reconnects on Home. To turn it off, remove the setting and restart the relay.

## Open CleanYourRoku when you press Home

Roku keeps the remote's Home button to itself: no app can change where it goes. The relay can follow it instead. Set `ROKU_LAUNCH_ON_HOME=1` in the relay computer's `.env` and restart the relay, with the same two conditions as above. It replaces `ROKU_LAUNCH_ON_WAKE`, so you don't need both.

The relay checks the TV several times a second. Whenever Roku Home is on screen, it looks once more and opens the launcher. That covers Home from the launcher or any other app, Back out of an app on a Roku TV, and turning the TV on. Roku keeps the launcher in memory, so it usually comes back a little over a second after the press. Roku Home can flash in between.

- **To stay on Roku Home** for Settings or Search, press Home four times in a row, each time as soon as the launcher is back. Roku Home then stays, Settings included, until you open an app or turn the TV off.
- **It waits** while the screensaver is on screen, and while the TV is off.
- **If the launcher doesn't open**, for example because it was deleted, the relay tries three times and then leaves Roku Home alone until you open an app.
