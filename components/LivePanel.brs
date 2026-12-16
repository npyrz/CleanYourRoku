' ===== The relay: fetching its feeds, the ticker on Home, and the Settings menu =====

sub lpInit()
    m.lpPanel = m.top.findNode("livePanel")
    m.lpMenu = m.top.findNode("livePanelMenu")
    m.lpMenuRows = m.top.findNode("livePanelMenuRows")
    m.lpLabels = { weather: "Weather", ai: "AI usage", positions: "My bets", markets: "Live odds", marketnews: "Market news", stocks: "Stocks", crypto: "Crypto", scores: "Scores", tech: "Tech news", ainews: "AI news", sports: "Sports news", local: m.city, news: "Top stories", hn: "Hacker News" }
    m.lpOrder = ["weather", "marketnews", "stocks", "scores", "tech", "positions", "markets", "crypto", "ainews", "sports", "local", "news", "hn", "ai"]
    m.lpEnabled = {}
    for each key in m.lpOrder
        m.lpEnabled[key] = true
    end for
    m.lpAuto = true      ' open the dashboard when Home is left alone
    m.lpVideos = []      ' skyline loops the relay can stream
    m.lpMedia = ""
    m.lpLayout = "overlay"
    m.lpShowing = false
    m.lpMode = ""
    m.lpData = {}
    m.lpOffsets = {}
    m.lpCategory = ""
    m.lpElapsed = 0
    m.lpDuration = 11
    m.lpTicksToFetch = 2
    m.lpOnline = false
    m.lpErrors = 0
    m.lpReceived = CreateObject("roTimespan")
    m.lpChoices = []
    m.lpMenuIndex = 0

    p = m.lpPanel
    m.lpParts = {
        surface: p.findNode("panelSurface"), edge: p.findNode("panelEdge"), rule: p.findNode("panelRule"), thumb: p.findNode("panelThumb"),
        kind: p.findNode("panelKind"), detail: p.findNode("panelDetail"), title: p.findNode("panelTitle"), fade: p.findNode("panelFade")
    }
    m.lpMenu.findNode("livePanelMenuTitle").font = uiFont("display", 48)
    m.lpMenu.findNode("livePanelMenuSubtitle").font = uiFont("medium", 23)

    section = CreateObject("roRegistrySection", "cleanyourroku")
    saved = invalid
    if section.Exists("livePanel") then saved = ParseJson(section.Read("livePanel"))
    if Type(saved) = "roAssociativeArray" then
        if saved.layout = "overlay" or saved.layout = "side" or saved.layout = "off" then m.lpLayout = saved.layout
        if Type(saved.auto) = "Boolean" or Type(saved.auto) = "roBoolean" then m.lpAuto = saved.auto
        if Type(saved.enabled) = "roAssociativeArray" then
            for each key in m.lpOrder
                if Type(saved.enabled[key]) = "Boolean" or Type(saved.enabled[key]) = "roBoolean" then m.lpEnabled[key] = saved.enabled[key]
            end for
        end if
    end if
    config = ParseJson(ReadAsciiFile("pkg:/source/live-panel.json"))
    m.lpEndpoint = ""
    if Type(config) = "roAssociativeArray" then
        if Type(config.endpoint) = "roString" or Type(config.endpoint) = "String" then m.lpEndpoint = config.endpoint
    end if
    ' Pictures and video live next to the feeds: /panel/<token> has them under /m/<token>/.
    if m.lpEndpoint <> "" then m.lpMedia = m.lpEndpoint.Replace("/panel/", "/m/") + "/"
    lpBuildHints()
    timer = m.top.findNode("livePanelTimer")
    timer.observeField("fire", "lpTick")
    timer.control = "start"
    lpLayout()
    lpNext(false)
end sub

sub lpSave()
    section = CreateObject("roRegistrySection", "cleanyourroku")
    section.Write("livePanel", FormatJson({ layout: m.lpLayout, enabled: m.lpEnabled, auto: m.lpAuto }))
    section.Flush()
end sub

sub lpFetch()
    if m.lpEndpoint = "" or m.lpTask <> invalid then return
    m.lpTask = CreateObject("roSGNode", "LivePanelTask")
    m.lpTask.endpoint = m.lpEndpoint
    m.lpTask.observeField("result", "lpReceive")
    m.lpTask.control = "run"
end sub

sub lpReceive()
    task = m.lpTask
    m.lpTask = invalid
    if task = invalid then return
    payload = invalid
    if task.result <> "" then payload = ParseJson(task.result)
    if Type(payload) = "roAssociativeArray" then
        if not m.lpOnline then print "LIVE PANEL: connected"
        m.lpOnline = true
        m.lpErrors = 0
        m.lpData = payload
        ' Poll at the next scheduled transition even if the dashboard is already open.
        if payload.musicChangeAt <> invalid and payload.serverTime <> invalid then
            remaining = payload.musicChangeAt - payload.serverTime
            if remaining > 0 and remaining < m.lpTicksToFetch then m.lpTicksToFetch = remaining
        end if
        if Type(payload.videos) = "roArray" then m.lpVideos = payload.videos
        m.lpReceived.Mark()
    else
        ' One missed reply is nothing; two in a row means the relay is gone.
        m.lpErrors = m.lpErrors + 1
        if m.lpErrors >= 2 then m.lpOnline = false
        if m.lpErrors >= 4 then m.lpData = {}
        m.lpTicksToFetch = 8
    end if
    if m.lpMode <> "" then lpDrawMenu()
    if m.lpCategory = "" then lpNext(false)
    if m.dash <> invalid then
        m.dash.media = m.lpMedia
        m.dash.online = m.lpOnline
        m.dash.data = m.lpData
    end if
    crSky()
end sub

sub lpWeather(kind as String, temp as Integer, fallback as Boolean)
    if m.lpPanel = invalid then return
    if fallback then
        m.lpWeather = { title: m.city + " weather is updating", detail: "Waiting for current conditions" }
    else
        m.lpWeather = { title: m.city + "  ·  " + temp.ToStr() + Chr(176) + "F  ·  " + crWeatherWord(kind),
            detail: "Open-Meteo" }
    end if
    if m.lpCategory = "weather" or m.lpCategory = "" then lpNext(false)
end sub

' Cards older than 45 minutes are hidden. Age is measured on the PC's clock
' (serverTime - fetchedAt) plus the time since the TV last heard from the PC,
' so a TV and PC whose clocks disagree still agree on what is stale.
function lpCards(key as String) as Object
    if key = "weather" then
        if m.lpWeather <> invalid then return [m.lpWeather]
        return [{ title: m.city, detail: "Loading current weather" }]
    end if
    feed = m.lpData[key]
    if Type(feed) <> "roAssociativeArray" then return []
    if Type(feed.cards) <> "roArray" or feed.cards.Count() = 0 then return []
    if feed.fetchedAt = invalid then return []
    serverNow = m.lpData.serverTime
    if serverNow = invalid then serverNow = CreateObject("roDateTime").AsSeconds()
    age = serverNow - feed.fetchedAt + m.lpReceived.TotalSeconds()
    limit = 2700
    if key = "ai" then limit = 86400     ' stamped with its own time; the PC it comes from sleeps at night
    if age > limit then return []
    return feed.cards
end function

function lpVisibleKeys() as Object
    visible = []
    for each key in m.lpOrder
        if m.lpEnabled[key] and lpCards(key).Count() > 0 then visible.Push(key)
    end for
    return visible
end function

sub lpNext(advance as Boolean)
    parts = m.lpParts
    visible = lpVisibleKeys()
    if visible.Count() = 0 then
        m.lpCategory = ""
        lpShow("Ticker", "Choose feeds in Settings, at the top of the screen", "Nothing to show right now", "")
        return
    end if
    idx = -1
    for n = 0 to visible.Count() - 1
        if visible[n] = m.lpCategory then idx = n
    end for
    if advance or idx < 0 then idx = (idx + 1) mod visible.Count()
    key = visible[idx]
    m.lpCategory = key
    cards = lpCards(key)
    offset = m.lpOffsets[key]
    if offset = invalid then
        offset = 0
    else if advance then
        offset = offset + 1
    end if
    m.lpOffsets[key] = offset
    item = cards[offset mod cards.Count()]
    title = ""
    detail = ""
    img = ""
    if Type(item) = "roAssociativeArray" then
        if item.title <> invalid then title = item.title
        if item.detail <> invalid then detail = item.detail
        ago = uiAgo(m.lpData.serverTime, item.ts)
        if ago <> "" and item.src <> invalid then detail = item.src + "  ·  " + ago
        if item.img <> invalid then img = m.lpMedia + item.img
    end if
    lpShow(m.lpLabels[key], detail, title, img)
    if advance then parts.fade.control = "start"
end sub

sub lpShow(kind as String, detail as String, title as String, img as String)
    parts = m.lpParts
    parts.kind.text = kind
    parts.detail.text = detail
    parts.title.text = title
    parts.thumb.visible = (img <> "")
    if img <> "" then parts.thumb.uri = img
    lpPlace()
end sub

' Lines up the words with the picture, when the story has one.
sub lpPlace()
    g = m.lpGeom
    if g = invalid then return
    parts = m.lpParts
    if g.side then
        y = 0
        if parts.thumb.visible then y = 190
        parts.kind.translation = [0, y]
        parts.title.translation = [0, y + 32]
        parts.title.maxLines = 6
        if y > 0 then parts.title.maxLines = 4
        parts.detail.translation = [0, y + 32 + parts.title.boundingRect().height + 10]
    else
        x = 30
        if parts.thumb.visible then x = 192
        parts.kind.translation = [x, 17]
        dx = x + parts.kind.boundingRect().width + 18
        parts.detail.translation = [dx, 19]
        parts.detail.width = g.w - dx - 30
        parts.title.translation = [x, 47]
        parts.title.width = g.w - x - 30
    end if
end sub

sub lpTick()
    m.lpTicksToFetch = m.lpTicksToFetch - 1
    if m.lpTicksToFetch <= 0 then
        m.lpTicksToFetch = 20
        lpFetch()
    end if
    crSky()
    dbIdle()
    if not lpSync() then return
    m.lpElapsed = m.lpElapsed + 1
    if m.lpElapsed >= m.lpDuration then
        m.lpElapsed = 0
        lpNext(true)
    end if
end sub

' Shows or hides the card right away; returns whether it is on screen.
function lpSync() as Boolean
    channelOpen = (m.channel <> invalid and m.channel.visible)
    showPanel = m.lpLayout <> "off" and m.lpMode = "" and not channelOpen and m.crPopOpen = "" and not m.dashOpen
    if showPanel <> m.lpShowing then
        m.lpShowing = showPanel
        m.lpPanel.visible = showPanel
    end if
    return showPanel
end function

' Bottom: a bar under the app tray. Side: the tray shrinks and the ticker uses its right end.
sub lpLayout()
    parts = m.lpParts
    side = (m.lpLayout = "side")
    parts.surface.visible = not side
    parts.edge.visible = not side
    parts.rule.visible = side
    if side then
        m.lpPanel.translation = [1410, 466]
        m.grid.translation = [160, 496]
        m.grid.scale = [0.76, 0.76]
        g = { side: true, w: 344 }
        parts.rule.translation = [-32, 0]
        parts.thumb.translation = [0, 0]
        parts.thumb.width = 344
        parts.thumb.height = 172
        parts.title.font = uiFont("bold", 25)
        parts.title.width = g.w
        parts.title.wrap = true
        parts.title.lineSpacing = 1
        parts.detail.width = g.w
        parts.detail.wrap = true
        parts.detail.lineSpacing = 1
        parts.detail.maxLines = 2
    else
        m.lpPanel.translation = [130, 928]
        m.grid.translation = [180, 439]
        m.grid.scale = [1.0, 1.0]
        g = { side: false, w: 1660 }
        parts.thumb.translation = [14, 14]
        parts.thumb.width = 144
        parts.thumb.height = 72
        parts.title.font = uiFont("bold", 27)
        parts.title.wrap = false
        parts.title.maxLines = 1
        parts.detail.wrap = false
        parts.detail.maxLines = 1
    end if
    parts.kind.font = uiFont("bold", 20)
    parts.detail.font = uiFont("medium", 19)
    m.lpGeom = g
    lpPlace()
    m.lpShowing = false
    m.lpPanel.visible = false
    lpSync()
end sub

sub lpOpen(mode as String)
    m.lpMode = mode
    m.lpMenuIndex = 0
    m.lpMenu.visible = true
    lpSync()
    ' Focus the menu itself: keys then bubble to HomeScene.onKeyEvent and never reach the grid.
    m.lpMenu.setFocus(true)
    lpDrawMenu()
end sub

sub lpCloseMenu()
    m.lpMenu.visible = false
    m.lpMode = ""
    if m.dashOpen then
        m.dash.setFocus(true)
    else if m.crSide <> "" then
        ' Opened from the rail: go back to the rail item, not the grid.
        crDrawSide()
        m.top.findNode("crSideBtns").setFocus(true)
    else
        m.grid.setFocus(true)
    end if
    lpLayout()
end sub

' "Market news" reads better as "market news" mid-sentence; names keep their capitals.
function lpLower(label as String) as String
    for each word in ["AI ", m.city, "Hacker"]
        if Left(label, Len(word)) = word then return label
    end for
    return LCase(Left(label, 1)) + Mid(label, 2)
end function

function lpMenuChoices() as Object
    choices = []
    choices.Push({ title: "Open the dashboard when idle", kind: "toggle", on: m.lpAuto, key: "auto" })
    choices.Push({ title: "Ticker on Home", kind: "layout", key: "layout" })
    for each key in m.lpOrder
        choices.Push({ title: "Ticker shows " + lpLower(m.lpLabels[key]), kind: "toggle", on: m.lpEnabled[key], key: key })
    end for
    return choices
end function

sub lpDrawMenu()
    choices = lpMenuChoices()
    m.lpChoices = choices
    if m.lpMenuIndex >= choices.Count() then m.lpMenuIndex = 0
    title = m.lpMenu.findNode("livePanelMenuTitle")
    subtitle = m.lpMenu.findNode("livePanelMenuSubtitle")
    title.text = "Settings"
    subtitle.text = "Changes save right away."
    if not m.lpOnline then
        subtitle.text = "Can't reach the relay on your laptop. Weather and apps still work."
    end if
    rows = m.lpMenuRows
    rows.removeChildrenIndex(rows.getChildCount(), 0)
    if choices.Count() = 0 then return
    start = 0
    if m.lpMenuIndex > 7 then start = m.lpMenuIndex - 7
    last = start + 7
    if last >= choices.Count() then last = choices.Count() - 1
    for idx = start to last
        lpDrawRow(rows, choices[idx], idx - start, idx = m.lpMenuIndex)
    end for
    ' Scroll cue: the list shows 8 rows, so say how many sit above and below.
    above = start
    below = choices.Count() - 1 - last
    if above > 0 or below > 0 then
        cue = rows.createChild("Label")
        cue.translation = [0, 566]
        cue.width = 940
        cue.height = 30
        cue.horizAlign = "right"
        cue.font = uiFont("medium", 19)
        cue.color = "0xEBEBF599"
        parts = []
        if above > 0 then parts.Push(above.ToStr() + " more above")
        if below > 0 then parts.Push(below.ToStr() + " more below")
        cue.text = parts.Join("   ")
    end if
end sub

sub lpDrawRow(rows as Object, choice as Object, slot as Integer, focused as Boolean)
    ink = "0x0B0D12FF"
    text = "0xFFFFFFFF"
    row = rows.createChild("Group")
    row.translation = [0, slot * 70]
    bg = row.createChild("Poster")
    bg.uri = "pkg:/images/ui/r20.9.png"
    bg.width = 940
    bg.height = 62
    label = row.createChild("Label")
    label.translation = [26, 0]
    label.width = 560
    label.height = 62
    label.vertAlign = "center"
    label.font = uiFont("medium", 26)
    label.text = choice.title
    if focused then
        bg.blendColor = "0xFFFFFFFF"
        label.color = ink
    else
        bg.blendColor = "0xFFFFFF14"
        label.color = text
    end if

    if choice.kind = "toggle" then
        track = row.createChild("Poster")
        track.uri = "pkg:/images/ui/chip.9.png"
        track.translation = [846, 13]
        track.width = 70
        track.height = 36
        knob = row.createChild("Poster")
        knob.uri = "pkg:/images/ui/dot.png"
        knob.width = 28
        knob.height = 28
        knob.blendColor = "0xFFFFFFFF"
        if choice.on then
            track.blendColor = "0x30D158FF"
            knob.translation = [884, 17]
        else
            track.blendColor = "0xFFFFFF33"
            if focused then track.blendColor = "0x0B0D124D"
            knob.translation = [850, 17]
        end if
    else if choice.kind = "layout" then
        names = ["overlay", "side", "off"]
        words = ["Bottom", "Side", "Off"]
        x = 500
        for i = 0 to 2
            selected = (names[i] = m.lpLayout)
            if selected then
                seg = row.createChild("Poster")
                seg.uri = "pkg:/images/ui/chip.9.png"
                seg.translation = [x, 13]
                seg.width = 132
                seg.height = 36
                seg.blendColor = "0xFFFFFFFF"
                if focused then seg.blendColor = "0x0B0D12FF"
            end if
            w = row.createChild("Label")
            w.translation = [x, 13]
            w.width = 132
            w.height = 36
            w.horizAlign = "center"
            w.vertAlign = "center"
            w.font = uiFont("bold", 21)
            w.text = words[i]
            if selected and focused then
                w.color = "0xFFFFFFFF"
            else if selected then
                w.color = ink
            else if focused then
                w.color = "0x0B0D1299"
            else
                w.color = "0xFFFFFF99"
            end if
            x = x + 140
        end for
    end if
end sub

' Remote hints along the bottom of the menu: a key cap, then what it does.
sub lpBuildHints()
    hints = m.lpMenu.findNode("livePanelMenuHints")
    x = 0
    for each pair in [["OK", "Select"], ["Up/Down", "Move"], ["Back", "Close"]]
        cap = hints.createChild("Label")
        cap.font = uiFont("bold", 19)
        cap.text = pair[0]
        cw = cap.boundingRect().width + 24
        bg = hints.createChild("Poster")
        bg.uri = "pkg:/images/ui/chip.9.png"
        bg.translation = [x, 0]
        bg.width = cw
        bg.height = 36
        bg.blendColor = "0xFFFFFF26"
        hints.removeChild(cap)
        hints.appendChild(cap)
        cap.translation = [x, 0]
        cap.width = cw
        cap.height = 36
        cap.horizAlign = "center"
        cap.vertAlign = "center"
        cap.color = "0xFFFFFFFF"
        lb = hints.createChild("Label")
        lb.font = uiFont("medium", 20)
        lb.text = pair[1]
        lb.color = "0xEBEBF5C8"
        lb.translation = [x + cw + 12, 0]
        lb.height = 36
        lb.vertAlign = "center"
        x = x + cw + 12 + lb.boundingRect().width + 40
    end for
end sub

sub lpMenuKey(key as String)
    if key = "back" or key = "options" then
        lpCloseMenu()
        return
    end if
    count = m.lpChoices.Count()
    if count = 0 then return
    if key = "up" then
        m.lpMenuIndex = (m.lpMenuIndex + count - 1) mod count
    else if key = "down" then
        m.lpMenuIndex = (m.lpMenuIndex + 1) mod count
    else if key = "OK" or ((key = "left" or key = "right") and m.lpChoices[m.lpMenuIndex].key = "layout") then
        choice = m.lpChoices[m.lpMenuIndex]
        if choice.key = "layout" then
            order = ["overlay", "side", "off"]
            at = 0
            for i = 0 to 2
                if order[i] = m.lpLayout then at = i
            end for
            if key = "left" then
                at = (at + 2) mod 3
            else
                at = (at + 1) mod 3
            end if
            m.lpLayout = order[at]
        else if choice.key = "auto" then
            m.lpAuto = not m.lpAuto
        else
            m.lpEnabled[choice.key] = not m.lpEnabled[choice.key]
        end if
        lpSave()
        m.lpElapsed = 0
        lpNext(false)
    else
        return
    end if
    lpDrawMenu()
end sub

' Called for key presses first. While the menu is open it takes every key.
function lpKey(key as String) as Boolean
    if m.lpMode <> "" then
        lpMenuKey(key)
        return true
    end if
    if key = "replay" and m.lpShowing then
        m.lpElapsed = 0
        lpNext(true)
        return true
    end if
    if key = "options" and (m.channel = invalid or not m.channel.visible) and m.crPopOpen = "" then
        lpOpen("feeds")
        return true
    end if
    return false
end function
