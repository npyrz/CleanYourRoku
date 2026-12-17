# Your own dashboard feed

![The dashboard with weather, AI usage, today's to-dos, a card each for Claude Duet and Dot, stocks and agents](media/dashboard-feed.jpg)

*Sample data, drawn by the app in a Roku simulator. This feed moved some of the cards and left out scores and bets.*

Optional. Point the dashboard at a web address of your own, and its two news cards become:

- **Today:** how many to-dos are open and done, and the first few open ones
- **Agents:** how many AI agents are waiting for you and how many are working

It can also fill [a card each for Claude Duet and Dot](#claude-duet-and-dot), with what those two assistants sent you.

The same address can also [choose what goes where](#choose-what-goes-where): which widget sits in which box of the dashboard, and which ones you leave out.

Anything that can answer a web request with a little JSON will do: a to-do app, a home server, a script.

**Nothing changes if you skip this.** The news cards, the other cards, the music and the settings on the TV stay as they are.

**Why the TV asks for it directly:** the feed doesn't go through the [relay](live-panel.md), so either one can be off without taking the other down. The TV only reads. It never sends anything back to your feed, so you can't tick off a to-do from the remote.

## Set it up

1. Add the address to `.env` on the computer where you build the app. The key is optional.

   ```
   DASHBOARD_FEED_URL=https://example.com/dashboard
   DASHBOARD_FEED_KEY=<YOUR_FEED_KEY>
   ```

2. Check that it answers, from another device on the TV's network. Type the key in place of the placeholder, or leave out `-H` and what follows if you don't use one:

   ```bash
   curl -i -H "Authorization: Bearer <YOUR_FEED_KEY>" https://example.com/dashboard
   ```

3. Run `python3 scripts/build_zip.py` and [install the new zip](../README.md#step-5-delete-upload-install). Keep the zip to yourself: it holds the address and the key.
4. Open the dashboard. The two cards switch over within a few seconds.

To go back to news for good, remove both lines, build and install again. The address is fixed at build time, so a new address or key also needs a new zip.

**Which address to use:**

- **The TV must be able to reach it.** A Roku can't join Tailscale or another VPN, so an address that only works there won't work on the TV. Use one on your home network, or a public one.
- **`https`** works with a certificate from a public authority for exactly that name. The TV checks it and refuses self-signed, expired or mismatched ones. There's no setting to turn that off.
- **`http`** is for your home network only. Anyone on that network could read the to-dos and the key as they pass, so make a key just for this, one that can read this feed and nothing else. The build refuses to send a key over `http` to a public IP address.
- If the feed runs on a home computer, let only the Roku's address through its firewall, as with [the relay](live-panel.md#run-the-relay).

## What your feed must send

The TV sends `GET` to your address, with `Accept: application/json` and, if you set a key, `Authorization: Bearer <YOUR_FEED_KEY>`. Answer with status 200, `Content-Type: application/json` and this:

```json
{
  "todos": { "open": 1, "done": 0, "items": ["sample task"] },
  "agents": { "connected": 1, "working": 1, "waiting": 0 }
}
```

| Field | What it is |
|---|---|
| `todos.open`, `todos.done` | Today's to-dos still open, and finished |
| `todos.items` | The text of the open ones, most important first. Plain text. An empty list is fine |
| `agents.connected` | How many of your computers are reporting in. At 0, the card says "No computers connected" and leaves out the other two numbers |
| `agents.working`, `agents.waiting` | Agents busy now, and agents waiting for your answer |

- Every field in the table is required, unless you [leave out both cards](#choose-what-goes-where). Counts are whole numbers, zero or more; the TV shows at most 999. Extra fields are ignored.
- The card fits five to eight to-dos, two lines each at most, then "+ 3 more".
- Keep the reply under 64 KB and answer within 6 seconds.
- Answer directly rather than with a redirect.
- Send only what may be seen on a TV in your living room. Leave out messages, IDs and anything private.
- If you don't have current numbers, answer with an error such as 503 instead of old ones. The TV can't tell how old they are.

## Claude Duet and Dot

Also optional, and new in version 1.1.24. If an app of yours takes messages from [Claude Duet](https://claude.ai) or ChatGPT's Dot, each can have a card that lists what it sent you. Add `duet`, `dot` or both to the reply, next to `todos` and `agents`:

```json
"duet": {
  "waiting": 1,
  "items": [
    { "text": "sample suggestion", "note": "Waiting for you", "waiting": true },
    { "text": "sample task", "note": "On today's list", "waiting": false }
  ]
}
```

| Field | What it is |
|---|---|
| `waiting` | How many are waiting for you. It's the number at the top of the card |
| `items[].text` | What it sent, as plain text. Two lines at most |
| `items[].note` | A few words below it in gray, such as where it is now. Can be empty |
| `items[].waiting` | `true` gives the line an orange dot, `false` a blue one |

- **Neither card has a box of its own,** so you only see them if you [give them one](#choose-what-goes-where): `duet` or `dot`.
- Put what's waiting first. Depending on the box, two to six lines fit, and the TV never reads past the eighth.
- An empty list is fine: the card says "Nothing right now".
- If one of the two is missing or wrong, only that card says "Nothing from your feed". The rest of your reply still counts.
- These assistants write about your day. Send only what may be seen on a TV in your living room.

## Choose what goes where

Also optional. Add a `layout` to the reply, and the dashboard rearranges itself the next time it asks:

```json
{
  "todos": { "open": 1, "done": 0, "items": ["sample task"] },
  "agents": { "connected": 1, "working": 1, "waiting": 0 },
  "layout": ["weather", "ai", "scores", "today", "agents", "stocks", "bets"]
}
```

That is the usual arrangement, and what you get without a `layout`. It's always a list of seven: one widget for each box, in this order.

| | Box | Size |
|---|---|---|
| 1 | Left, top | 440 × 344 |
| 2 | Left, bottom | 440 × 516 |
| 3 | Middle, the wide one on top | 880 × 244 |
| 4 | Middle, bottom left | 428 × 616 |
| 5 | Middle, bottom right | 428 × 616 |
| 6 | Right, top | 440 × 512 |
| 7 | Right, bottom | 440 × 348 |

| Name | What it shows |
|---|---|
| `weather` | The weather now and over the next six hours |
| `ai` | AI usage |
| `scores` | Scores |
| `today`, `agents` | The two cards above, or news while there's nothing to show |
| `duet`, `dot` | What [Claude Duet or Dot](#claude-duet-and-dot) sent you. From version 1.1.24 |
| `stocks` | Stocks and crypto, taking turns |
| `bets` | Your Polymarket bets and the live odds, taking turns |
| `news` | Market, local and top stories |
| `tech` | Tech, sports, AI and Hacker News stories |
| `""` | Nothing |

- Any widget fits any box, and draws itself to suit. A smaller box shows fewer rows.
- Use each name once. If the list is wrong in any way, the TV ignores it, shows the usual arrangement, and still shows your to-dos and agents. A name the app doesn't know yet counts as wrong, so update the app before you send a new one.
- The TV remembers the last arrangement, so it stays when your feed is off.
- **The boxes themselves can't move.** Their frosted glass is part of the skyline video. For the same reason an empty box is still a blank pane of glass while the video plays. Over the still photo it disappears.
- **You can leave out `todos` and `agents`,** but only both together, and only with a `layout` in the reply. If one of the two cards still has a box, it shows news.

## When it doesn't answer

The TV asks every 20 seconds while the dashboard is open, and not at all otherwise. After one bad reply it keeps the cards and tries again 5 seconds later. After two in a row it goes back to the news, within about 40 seconds, and it keeps trying. A bad reply is a timeout, any status but 200, or anything that doesn't match the description above. The Duet and Dot cards stay where they are and say "Nothing from your feed" until it's back.

**Want an on/off switch?** Put it in the app behind your feed. While it's off, answer with an error such as 503, and the TV shows the news instead. Turn it back on and the cards return. Either way takes about half a minute, with nothing to rebuild or install. To take off just some cards, send a `layout` without them.

**Only seeing news?** Try the `curl` command above from another device on the same network. `401` means the key is wrong, or the feed only answers the TV's own address. If the reply looks right there, compare each field with the table: one missing or misspelled field turns down the whole reply.

**What's been tested:** Today and Agents on one onn. Roku TV (Roku OS 16), with a feed over `http` on the home network. The Duet and Dot cards have only been in the simulator so far. Every fallback above, and every widget in every size of box, was tried in a Roku simulator with made-up data, not on the TV. `https` hasn't been tried on a real Roku.
