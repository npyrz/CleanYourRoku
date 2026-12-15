' ===== Shared look: Inter at any size, one set of colours, weather pictures =====
' Weights: display (big numerals), bold (titles), medium, regular.
function uiFont(weight as String, size as Integer) as Object
    if m.uiFonts = invalid then m.uiFonts = {}
    key = weight + size.ToStr()
    if m.uiFonts[key] = invalid then
        files = { display: "InterDisplay-SemiBold", bold: "Inter-SemiBold", medium: "Inter-Medium", regular: "Inter-Regular" }
        f = CreateObject("roSGNode", "Font")
        f.uri = "pkg:/fonts/" + files[weight] + ".ttf"
        f.size = size
        m.uiFonts[key] = f
    end if
    return m.uiFonts[key]
end function

function uiColours() as Object
    return { text: "0xFFFFFFFF", soft: "0xEBEBF5C8", faint: "0xEBEBF599", line: "0xFFFFFF24",
        green: "0x30D158FF", red: "0xFF6259FF", orange: "0xFF9F0AFF", yellow: "0xFFD60AFF",
        blue: "0x4DA3FFFF", cyan: "0x64D2FFFF", purple: "0xCF8BF7FF", pink: "0xFF6F8DFF", ink: "0x0B0D12FF" }
end function

' "12m ago", measured on the relay's clock so a TV with the wrong time still gets it right.
function uiAgo(serverTime as Dynamic, ts as Dynamic) as String
    if ts = invalid or serverTime = invalid then return ""
    mins = Int((serverTime - ts) / 60)
    if mins < 1 then return "now"
    if mins < 60 then return mins.ToStr() + "m ago"
    if mins < 1440 then return Int(mins / 60).ToStr() + "h ago"
    return Int(mins / 1440).ToStr() + "d ago"
end function

' Colour picture for a kind of weather (images/ui/wx_*.png, drawn by scripts/make_ui_art.py).
function uiWeatherIcon(kind as String, day as Dynamic) as String
    name = "cloud"
    if kind = "clear" or kind = "golden" then
        name = "sun"
        if day = 0 then name = "moon"
    else if kind = "partly" then
        name = "partly"
        if day = 0 then name = "partly-night"
    else if kind = "drizzle" or kind = "rain" then
        name = "rain"
    else if kind = "snow" or kind = "storm" or kind = "fog" then
        name = kind
    end if
    return "pkg:/images/ui/wx_" + name + ".png"
end function
