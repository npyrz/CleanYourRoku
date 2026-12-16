# Credits

## Inspiration

**[Gathin23/cleanyourtv](https://github.com/Gathin23/cleanyourtv)** is the project that started it all. Gathin used Claude Code to clean the ads and clutter off an Android TV, shared it, and it went viral. That showed a lot of people, me included, that you don't have to accept the home screen your TV ships with.

cleanyourtv covers Android and Google TVs. CleanYourRoku takes the same idea to Roku, which works completely differently and needed its own approach. Thank you, Gathin, for opening the door.

---

## Tools

| Tool | What it was used for |
| --- | --- |
| [Claude](https://claude.ai) | Research and thinking partner: talking through the problem and planning the approach |
| [Claude Code](https://claude.com/claude-code) | Coding partner for the launcher, scripts and docs |
| Python | Helper scripts that talk to the TV over your Wi-Fi network |
| BrightScript | Roku's programming language, used to build the CleanYourRoku launcher |
| Midjourney | Artwork |
| ChatGPT image generation | Artwork |
| Figma | Designing the home screen layout and banner |
| [Inter](https://github.com/rsms/inter) | Launcher and dashboard font (SIL Open Font License 1.1; licence in `fonts/`) |
| [Open-Meteo](https://open-meteo.com), Polymarket, Yahoo Finance, CNBC, Coinbase, NPR, Block Club Chicago, TechCrunch, The Verge, Ars Technica, Hacker News, alternative.me, ESPN, Google News (local news outside Chicago), Claude/OpenAI/GitHub status pages, LiteLLM price list (AI cost) | Public data shown on the dashboard |
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) and [FFmpeg](https://ffmpeg.org) | Preparing the optional dashboard music and the skyline video |

### Chicago footage

The moving skyline (`scripts/make_skyline.py`) and the two still pictures in `images/weather/` are cut from these clips, slowed down, colour graded and given added weather.

| Clip | By | License |
| --- | --- | --- |
| [Every Angle of Downtown Chicago Captured by Drone!](https://commons.wikimedia.org/wiki/File:EVERY_ANGLE_OF_DOWNTOWN_CHICAGO_CAPTURED_BY_DRONE!.webm) | Life with Neil | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) |
| [Chicago Birdview](https://commons.wikimedia.org/wiki/File:Chicago_Birdview.webm) | Anton Koldaev | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) |
| [Chicago Day and Night](https://commons.wikimedia.org/wiki/File:Chicago_Day_and_Night.webm) | eli noto | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) |
| [Aerial views at night of Downtown Chicago](https://commons.wikimedia.org/wiki/File:Aerial_views_at_night_of_Downtown_Chicago,_Illinois,_USA.webm) and [at sunrise](https://commons.wikimedia.org/wiki/File:Aerial_views_at_sunrise_of_Chicago,_Illinois,_USA.webm) | the Dronalist | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) |
| Clips [1773](https://mixkit.co/free-stock-video/chicago-city-at-late-afternoon-1773/) and [46192](https://mixkit.co/free-stock-video/time-lapse-of-a-storm-over-chicago-city-46192/) | Mixkit | Mixkit Free License |

Videos that use the CC BY-SA clip (`cloudy-day`, `snow-day` and `fog-day`) carry the same license if you share them.

The pictures and the clip in `docs/media/` show the launcher over footage by Life with Neil, eli noto and the Dronalist (CC BY 3.0) and Mixkit, changed as described above. App logos, team names and team logos in them belong to their owners. The data in them is made up.

AI tools helped build this project. The decisions about what it does, and what ends up on your screen, were made by a person. See [ABOUT.md](ABOUT.md) for how that worked.

---

## Contributors

Everyone who adds notes, fixes or before-and-after stories gets listed here. See [CONTRIBUTING.md](CONTRIBUTING.md) to add yours.

- **Damien Pressley ([UX Dreamer](https://github.com/uxdreamer))**, creator

---

*CleanYourRoku is unofficial and not affiliated with, endorsed by or sponsored by Roku, Inc. All product names and logos belong to their respective owners.*
