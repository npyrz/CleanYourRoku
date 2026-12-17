# CleanYourRoku

**Debloat your Roku TV over Wi-Fi and get an Apple TV-style home, with a live dashboard over a moving Chicago skyline.**

[![Home with app tiles over a golden-hour Chicago skyline, then a glass dashboard whose cards turn while the sky changes to a snowy night](docs/media/showcase.webp)](docs/media/showcase.mp4?raw=true)

*Select the picture to [download the full-quality video](docs/media/showcase.mp4?raw=true) (1080p, 23 seconds, 7 MB). These are the launcher's real screens with made-up sample data: the bets, balances, AI usage, prices, scores and headlines aren't real. Roku screenshots can't include video, so the screens were placed over the same skyline loops the TV plays.*

> **This is a fork of [UXDreamer/CleanYourRoku](https://github.com/UXDreamer/CleanYourRoku).** The guides and the original launcher are UX Dreamer's work. This fork adds everything in the clip above.

## What this fork adds

- [Favorite apps and local weather](#apps-and-location), [dashboard music](#dashboard-music) and [automatic launch on wake](docs/live-panel.md#open-cleanyourroku-when-the-tv-turns-on)
- **A moving Chicago skyline** behind Home that follows the real weather and time of day
- **A full-screen dashboard** for when nothing is playing: stocks, crypto, live scores, market, AI, tech and sports news, weather, Polymarket, and how much of your Claude and Codex plans is left
- **Your own to-dos and AI agents** on the dashboard, and what Claude Duet and ChatGPT's Dot sent you, [if you want them](docs/dashboard-feed.md), from any web address that sends a little JSON. [Apollo](https://github.com/npyrz/Apollo) is one app that does
- **A frosted-glass look** for Home, the dashboard and Settings, with an optional news ticker
- **A small relay** that runs on any always-on computer at home and feeds the TV. Your keys stay on that computer in a git-ignored `.env`; the TV only gets the relay's address and a token for it

| The same Home, six kinds of weather | The dashboard on a snowy night |
| --- | --- |
| ![Home over the skyline on a clear morning, at golden hour, on a clear night, in rain, in a storm and in snow](docs/media/weather.jpg) | ![The dashboard at night in the snow: weather, AI usage, live scores, news, stocks and sample bets on glass cards](docs/media/dashboard-snow.jpg) |

**Set it up:** install the launcher with the [steps below](#install), then follow [docs/live-panel.md](docs/live-panel.md) for the relay, the video and the remote keys. The launcher works without the relay: you get your apps, the weather and a still skyline. This fork has been tested on one onn. Roku TV (Roku OS 16).

---

## The original project

![The original CleanYourRoku launcher v1.1: rounded app tiles over a movie theater background, a clock and date in the top right, and Music and Video buttons on the left](site/images/launcher-v1-1.jpg)

*The original CleanYourRoku v1.1: your apps only, rounded tiles, a clock, and a Music button that plays from your own Jellyfin server. The rest of this page comes from the original, and its screenshots show that version.*

Recommender systems decide a lot of what we watch. They pick the rows, the order, and the "next" thing before we've had a chance to choose. This project is about taking some of that control back.

CleanYourRoku is a guide and toolkit for turning off the tracking your Roku ships with, then replacing the cluttered home screen with the **CleanYourRoku launcher**, a custom home screen that shows only your apps, in the order you pick.

The launcher also has **My Channel**, a personal tile for your own family album. It holds a family tree, photos, videos, recipes, music and links, all from one settings file. Your videos and music can stream from your own [Jellyfin](docs/jellyfin.md) server. The album in this repo is filled with made-up sample family content for you to replace.

**New in the original's v1.1** (in this fork, Dashboard and Settings replace the Video button, and Music shows only once Jellyfin is set up):

- **Clock and date** in the top right.
- **Rounded app tiles** in a smaller, centered grid. The tile you're on grows slightly and gets a cherry-red glow, so it's easy to see from the couch.
- **Music button** to the left of your apps. It opens a pop-up with Songs, Artists, Albums, Playlists and Recently Played from your own [Jellyfin](docs/jellyfin.md#4-the-music-button) server, a Now Playing line, and Play/Pause on your remote.
- **Video button**, a placeholder for now. Video is coming in the next update.
- **Smaller download.** The big pictures load from cleanyourroku.com, with tiny copies in the app in case the site can't be reached.

It was built with AI as a partner, not a decision-maker. Claude helped write code and work through problems, but every choice about what goes on the screen was made by a person. That's the whole point. You'll see the same idea throughout: every section explains *why*, not just *how*, so you can decide for yourself what's worth changing.

Built by **Damien Pressley ([UX Dreamer](https://github.com/uxdreamer))**, a Human Systems Engineering grad student at Arizona State University.

> Inspired by [Gathin23/cleanyourtv](https://github.com/Gathin23/cleanyourtv), which does this for Android and Google TVs. Roku wasn't covered, so this project fills that gap.

---

## Why this exists

**Tracking is on by default, and it's buried.** Out of the box, Roku collects data about what you watch and uses it for ads. Roku-built TVs can go further and recognize what's on screen from other inputs too. The switches to turn this off exist, but they're spread across several menus and most people never find them.

**Your own apps come last.** On the Roku home screen, the apps you installed sit below rows of recommendations like these:

- Top picks for you
- Your next watch
- Kids and Family
- TV Shows
- Live TV
- Continue Watching

To reach something you chose, you scroll past things that were chosen for you.

**The ad panel can't be turned off.** The large panel on the right side of the home screen is advertising space. No setting removes it.

Why it matters: the layout of a home screen is a decision about attention. When the default puts recommendations first, it shapes what we watch, often without us noticing. A home screen that starts with *your* apps puts that decision back with you.

---

## Before and after

| Stage | Screenshot | What changed |
| --- | --- | --- |
| **Roku home, before** | ![Roku home before](images/roku-before.jpg) | Stock home screen (phone photos). Recommendation rows first, your apps below, ad panel on the right. |
| **Roku, after settings cleanup** | ![Roku after settings cleanup](images/roku-after-settings.jpg) | Tracking turned off in Settings. Less personalized, but the ad panel is still there. Settings alone can only go so far. |
| **Launcher v0** | ![Launcher v0](images/dreamer-tv-v0.jpg) | A plain text list of apps (recreated). Proof that a custom launcher could run on the TV at all. |
| **Launcher v1** | ![Launcher v1](images/dreamer-tv-v1.jpg) | Seven apps with logos. The first version that felt like a real home screen. |
| **Launcher v2** | ![Launcher v2](images/dreamer-tv-v2-1.jpg) | The full 17-app grid, plus a tile with the early Dreamer TV artwork. No rows, no ads, just apps. |

<details>
<summary>See the rest of the v2 grid</summary>

The v2 grid scrolls four tiles at a time. These are the remaining pages:

![Launcher v2, page 2](images/dreamer-tv-v2-2.jpg)
![Launcher v2, page 3](images/dreamer-tv-v2-3.jpg)
![Launcher v2, page 4](images/dreamer-tv-v2-4.jpg)

</details>

Early test builds were called **Dreamer TV**, which is why that name appears on the tile in these screenshots. The launcher is now simply CleanYourRoku. The default grid has 21 apps. My Album is optional.

Why show the whole arc: the early versions were rough, and that's on purpose. Building in small steps made it easy to check each change against the question "is this what I actually want to see?"

---

## What's inside

| Path | What it covers | Code needed? |
| --- | --- | --- |
| [docs/roku-privacy-settings.md](docs/roku-privacy-settings.md) | **Step 0.** Every privacy and tracking setting worth changing, and what each one does. | No |
| [docs/roku-setup.md](docs/roku-setup.md) | The full install guide, plus publishing as a private beta. | A little |
| [docs/live-panel.md](docs/live-panel.md) | **This fork:** the dashboard, the news ticker, the moving skyline and the relay that feeds them. | A little |
| [docs/dashboard-feed.md](docs/dashboard-feed.md) | **This fork:** showing your own to-dos, AI agents and assistants on the dashboard, choosing what goes where, and the JSON to send. | A little |
| [docs/my-channel.md](docs/my-channel.md) | Making My Channel yours from one settings file. | A little |
| [docs/jellyfin.md](docs/jellyfin.md) | Streaming your own videos and music, with your API key kept out of Git. | A little |
| [docs/vizio.md](docs/vizio.md) | Notes for Vizio TVs. | No |
| [docs/ad-muter.md](docs/ad-muter.md) | The ad muter: what it does and how to run it. | Yes |
| [docs/faq.md](docs/faq.md) | Common questions and troubleshooting. | No |
| [docs/research.md](docs/research.md) | The research behind the project. | No |
| `manifest`, `source/`, `components/`, `images/`, `mychannel.json` | The launcher app (BrightScript). | Yes |
| [scripts/](scripts/) | Helper scripts (Python) that talk to the TV over your Wi-Fi network. | Yes |

---

## Apps and location

Skip this section to keep the [original 21 apps in order](source/home.json) and Chicago weather. Copy [config.example.json](config.example.json) to **`config.local.json`** at the repository root to customize them. All top-level fields are optional. For example, to put YouTube and Netflix first and hide Hulu, save this file.

```json
{
  "favorites": ["837", "12"],
  "hidden": ["2285"],
  "location": {
    "city": "Seattle",
    "latitude": 47.6062,
    "longitude": -122.3321,
    "timezone": "America/Los_Angeles"
  }
}
```

- **Favorites** appear once, in the order given. The remaining apps follow in their original order. Home fits six apps per row. Hidden IDs win over favorites. These settings only change the grid and leave installed apps and logins alone.
- **Custom catalog**. To replace the entire list, add `"apps": [["YouTube", "837"], ["Netflix", "12"]]` and use only IDs from that list in favorites and hidden. Use strings for IDs and keep at least one app visible. Add `["My Album", "mychannel"]` for [My Channel](docs/my-channel.md).
- **Location**. Use your city's approximate center and IANA time zone. The TV sends the coordinates to Open-Meteo for weather and daylight. Set the Roku clock to the same zone for hourly forecasts. The skyline footage still depicts Chicago. Location is manual so no IP lookup is needed.
- **Relay**. Copy the same file to the relay root and restart it for local news and time. Chicago uses Block Club Chicago. Other cities use a Google News city search. Set `"localFeed"` to an HTTPS RSS URL to choose a source instead. Set `"teams": ["SEA", "UW"]` to prioritize ESPN abbreviations. Outside Chicago there are no preset teams. An existing `PANEL_TIMEZONE` overrides the configured zone.

Run Step 3 for new logos, then Steps 4 and 5 after any change to apps or weather. To reset, remove the local file from both computers, rebuild, reinstall and restart the relay. Git ignores both local configs. Keep your built zip private because it contains the selected city, coordinates, apps, relay connection and any dashboard feed you set.

## Dashboard music

On the [relay computer](docs/live-panel.md), install the optional dependencies with `python3 -m pip install -U yt-dlp imageio-ffmpeg`. Copy [music.example.json](music.example.json) to **`music.local.json`** beside `.env`. Add individual links in playback order, replacing these placeholders with tracks you have permission to download and play.

```json
{
  "tracks": [
    "https://www.youtube.com/watch?v=VIDEO_ID",
    "https://soundcloud.com/ARTIST/TRACK",
    "https://example.com/song.mp3",
    {"spotify": "https://open.spotify.com/track/ID", "audio": "https://example.com/authorized.mp3"}
  ]
}
```

Restart the relay after editing. No TV rebuild is needed for playlist changes. The relay caches full recordings in `build/dashboard-music/`, including sets longer than an hour. A first import or rebuild of a long playlist can take a while. Allow about 150 MB per hour for cached MP3s and the dashboard soundtrack together, plus temporary space for the current download.

Use individual recordings. The relay skips unavailable links and broadcasts yt-dlp identifies as live. Public YouTube and SoundCloud links depend on source availability and yt-dlp support. Some YouTube links require a JavaScript runtime and updated yt-dlp. Spotify share links are references only. Supply a playable alternate `audio` URL or the track is skipped.

Press **Play/Pause** on Home to open the dashboard or let it open when idle. The [moving skyline](docs/live-panel.md#the-skyline-video) keeps playing across song changes. Tracks advance automatically and repeat the list. When the skyline changes with the weather or time of day, the music picks up where it was after a short pause. The combined stream restarts after about 12 hours, so longer queues may restart before the last song. Use the TV volume and mute buttons. **Back** stops the music. An empty `tracks` list or missing file keeps the dashboard silent.

For simultaneous music and video, update both the launcher and the relay to version 1.1.20 or later. Existing skyline clips work as they are. If a scene is missing or combined playback fails, the dashboard can still play MP3s over a still image.

If a previous version cached a set that stops at exactly one hour, stop the relay, move `build/dashboard-music/` aside and restart the updated relay. It will rebuild the playlist from `music.local.json` as long as the original links still work. Keep the old folder until you verify the new audio. Already complete sets need no rebuild.

### Optional shuffle

Add `"shuffle": true` next to `"tracks"` to start with a random track each time you open the dashboard, and go on to another random one when it ends. Every track plays once before any repeats, and the ones you heard last go to the back. The order is yours to choose: without `shuffle`, tracks play as listed. An `overnight` section has its own `shuffle` setting.

```json
{
  "shuffle": true,
  "tracks": ["https://soundcloud.com/ARTIST/SET-1", "https://soundcloud.com/ARTIST/SET-2"]
}
```

Restart the relay after editing. The first start with `shuffle` prepares each track's audio again, which takes a while for long sets.

### Optional overnight playlist

With launcher 1.1.21 and its matching relay, add an `overnight` section to `music.local.json` to switch playlists while the dashboard stays open. The relay uses the configured local time zone. Times use a 24-hour clock. The example starts the second playlist at 22:00 and returns to the main list at 07:00.

```json
{
  "tracks": ["https://example.com/day.mp3"],
  "overnight": {
    "from": "22:00",
    "until": "07:00",
    "tracks": ["https://example.com/night.mp3"]
  }
}
```

Restart the relay after editing. Leave out `overnight` for a single all-day playlist, or set its `tracks` to `[]` for quiet hours. The switch follows local time through daylight saving changes. An unavailable overnight playlist stays silent.

## Install

### Step 0: Privacy settings (no code needed)

Start here even if you never install anything else. Changing a handful of settings on the Roku itself turns off most of the tracking and ad personalization. It takes about ten minutes and you can undo all of it.

Why first: it's the biggest privacy win for the least effort, and it doesn't require trusting any code from this repo.

Full walkthrough: [docs/roku-privacy-settings.md](docs/roku-privacy-settings.md)

### Step 1: Turn on developer mode

Roku has a built-in developer mode that lets you install your own app from a computer on the same Wi-Fi network. It doesn't go through the Roku Channel Store.

1. On your Roku remote press: **Home ×3, Up ×2, Right, Left, Right, Left, Right**.
2. Write down the IP address on screen. These steps call it `<ROKU_IP>`.
3. Select **Enable installer and restart**, then accept the agreement.
4. Set a password, and keep it out of anything you share.

Why sideloading: it's the only way to put a custom home screen on a Roku without modifying the TV's firmware. Nothing is hacked or permanently changed. You can remove it from the install page.

### Step 2: Get the code

```bash
git clone https://github.com/npyrz/CleanYourRoku.git
cd CleanYourRoku
```

Want the original without the dashboard? Clone `https://github.com/uxdreamer/CleanYourRoku.git` instead.

### Step 3: Choose your apps and pull their logos

Use Python 3.10 or newer. Install dependencies with `python3 -m pip install pillow tzdata`, then list the apps installed on your Roku:

```bash
python3 scripts/pull_logos.py --roku <ROKU_IP> --list
```

Choose your [favorites, hidden apps and city](#apps-and-location) or keep the defaults. Then pull their logos.

```bash
python3 scripts/pull_logos.py --roku <ROKU_IP>
```

Why pull them yourself: app logos are other companies' trademarks, so they aren't in this repo. `pull_logos.py` asks your own Roku for the icons of the apps you listed and saves them to `images/` on your computer. `.gitignore` keeps them out of Git. Until you run it, app tiles stay blank, and the logo downloader skips apps that aren't installed. Hide those IDs to remove blank tiles.

If you get a 403 error, see the [FAQ](docs/faq.md#i-get-a-403-error).

### Step 4: Zip

From the repo folder:

```bash
python3 scripts/build_zip.py
```

Why this script: it packs only the app, with `manifest` at the top level of the zip, where the Roku needs it, and writes it to `build/cleanyourroku.zip`. Don't right-click and compress the whole folder. The install will fail.

Using Jellyfin? Build with [these steps](docs/jellyfin.md#3-build-with-your-real-values) instead.

### Step 5: Delete, Upload, Install

1. On your computer, go to `http://<ROKU_IP>` and log in with username `rokudev` and the password you set.
2. **Delete:** if an app is already installed, delete it first.
3. **Upload:** choose `build/cleanyourroku.zip`.
4. **Install:** click Install. The launcher opens on your TV.

Repeat Steps 4 and 5 whenever you change something. Why delete first: Roku allows one sideloaded app at a time, and replacing it in place doesn't always pick up every change.

More detail: [docs/roku-setup.md](docs/roku-setup.md)

---

## Jellyfin setup

The sample videos and music in My Album stream from a [Jellyfin](https://jellyfin.org) server, so they won't play until you set up your own or replace them. The launcher works fine without it.

The short version:

1. Install Jellyfin on a computer at home and add your videos and music.
2. Create an API key in Jellyfin's admin dashboard.
3. Add your items to `mychannel.json`, and leave `YOUR_JELLYFIN_IP` and `YOUR_JELLYFIN_API_KEY` exactly as they are.
4. For the **Music button**, find your music library ID and user ID ([how](docs/jellyfin.md#4-the-music-button)). Leave the placeholders in `source/jellyfin.json` as they are.
5. Put your real values in environment variables and build with the [Jellyfin build steps](docs/jellyfin.md#3-build-with-your-real-values).

**Keep your API key out of Git.** Never type the real key, IP or IDs into `mychannel.json` or `source/jellyfin.json`, because both files are tracked. The build steps fill them into a copy in `build/`, which is git-ignored, so the real values only exist on your computer and your Roku. The finished zip holds your key, so don't share it.

Full guide: [docs/jellyfin.md](docs/jellyfin.md)

---

## Honest limits

Better to know these up front:

- **Tested on a few devices.** This fork's launcher and dashboard have only been tested on one onn. Roku TV (Roku OS 16). The original's Roku steps and launcher have only been tested on Damien's own Roku streaming player (a box plugged into a TV). The Vizio guide was tested on his Vizio TV. Roku-built TVs and other Roku models may behave differently. If you try it on another device, please share how it went.
- **One sideloaded app at a time.** Installing a new zip replaces the old one.
- **Home goes to Roku's home.** On the streaming player, Back from an app you opened through the launcher brings you back to the launcher; on the onn. Roku TV it goes to Roku's home. The Home button on your remote always opens Roku's own home screen, and a sideloaded channel can't change that.
- **It curates, it doesn't control.** The launcher changes what you *see*. It doesn't uninstall apps, block them, or lock anything down. It's not a parental control tool.
- **Some sample QR codes need work from you.** Links QR codes stay blank until you run `make_qr.py`, and the Family profile QR codes aren't included. See [docs/my-channel.md](docs/my-channel.md#step-by-step).

Why list these: a tool about agency should be honest about what it can and can't do, so you can make an informed choice.

---

## Built with

- **[Claude](https://claude.ai)** and **[Claude Code](https://claude.com/claude-code)**: coding partner for the launcher, scripts, and docs
- **Python**: helper scripts that talk to the TV over the network
- **BrightScript**: Roku's language, used for the CleanYourRoku launcher
- **Midjourney** and **ChatGPT image generation**: artwork and tiles
- **Figma**: designing the home screen layout
- **Jellyfin**: streaming your own videos and music
- **Terminal**: where it all comes together

### Phone remote (work in progress)

<img src="images/phone-remote.png" alt="Phone remote with a one-tap button that opens the launcher, shown with its earlier label, Dreamer TV" width="240" align="right">

[`scripts/rokuremote.py`](scripts/rokuremote.py) runs a small web page from your computer that you open on your phone. It's a remote with big buttons and a one-tap **CleanYourRoku** button at the top. (The screenshot shows the button's earlier label, Dreamer TV.)

**Right now only the CleanYourRoku button works.** The other buttons are still being fixed. That one button is the useful part anyway: it opens the launcher in one tap from anywhere, including Roku's own home screen after you've pressed Home.

To try it, run `ROKU_IP=<ROKU_IP> python3 scripts/rokuremote.py` and open `http://<YOUR_COMPUTER_IP>:8001` on your phone.

<br clear="right">

---

## Research

This project grew out of coursework on recommender systems and human agency. It's the smart TV case study in my HSE 524 paper.

- **"From Audience to Main Character"** (HSE 524, link coming soon)

More background in [docs/research.md](docs/research.md).

---

## Contributing

Contributions are welcome, especially:

- Results from other Roku devices, including Roku-built TVs, and from other Vizio models
- Privacy settings that are missing or have moved in newer Roku OS versions
- Fixes and clearer explanations in the docs

For the launcher and the guides, open an issue or a pull request on the [original project](https://github.com/uxdreamer/CleanYourRoku). For the dashboard, relay or skyline, [open an issue](https://github.com/npyrz/CleanYourRoku/issues/new) or a pull request here. If you're adding a step, please include the *why* along with the *how*.

---

## Credits

- [Gathin23/cleanyourtv](https://github.com/Gathin23/cleanyourtv), the original inspiration for Android and Google TVs
- Built by Damien Pressley (UX Dreamer), with Claude as a partner
- The dashboard, relay and moving skyline were added in this fork, also with Claude
- Skyline footage, fonts and data sources: [CREDITS.md](CREDITS.md)

---

## License

[MIT](LICENSE) © 2026 Damien Pressley

*Unofficial. Not affiliated with, endorsed by, or sponsored by Roku, Inc. or Vizio, Inc.*
