' Reads a reply from your own dashboard feed (docs/dashboard-feed.md). Returns only what the
' dashboard draws, checked and trimmed, or invalid if any part of it is missing or not as described.
' The arrangement is the exception: a wrong one counts as none, and the to-dos and agents still show.
function dfRead(body as String) as Dynamic
    if body = "" or Len(body) > 65536 then return invalid
    reply = ParseJson(body)
    if Type(reply) <> "roAssociativeArray" then return invalid
    todos = reply.todos
    agents = reply.agents
    layout = dfLayout(reply.layout)
    if todos = invalid and agents = invalid and layout <> invalid then return { layout: layout }
    if Type(todos) <> "roAssociativeArray" or Type(agents) <> "roAssociativeArray" then return invalid
    if Type(todos.items) <> "roArray" then return invalid
    for each count in [todos.open, todos.done, agents.connected, agents.working, agents.waiting]
        if not dfIsCount(count) then return invalid
    end for
    items = []
    for each item in todos.items
        if Type(item) <> "roString" and Type(item) <> "String" then return invalid
        text = Left(item, 200).Replace(Chr(13), " ").Replace(Chr(10), " ").Replace(Chr(9), " ").Trim()
        if text <> "" and items.Count() < 8 then items.Push(text)
    end for
    return {
        layout: layout,
        todos: { open: dfCap(todos.open), done: dfCap(todos.done), items: items },
        agents: { connected: dfCap(agents.connected), working: dfCap(agents.working), waiting: dfCap(agents.waiting) }
    }
end function

' Which widget goes in each box when the feed doesn't say: the order of dbLayout() in Dashboard.xml.
function dfUsualLayout() as Object
    return ["weather", "ai", "scores", "today", "agents", "stocks", "bets"]
end function

' Seven widget names, each used once at most, with "" for an empty box. Anything else is invalid.
function dfLayout(v as Dynamic) as Dynamic
    if Type(v) <> "roArray" then return invalid
    if v.Count() <> 7 then return invalid
    unused = dfUsualLayout()
    unused.Append(["news", "tech"])
    layout = []
    for each name in v
        if Type(name) <> "roString" and Type(name) <> "String" then return invalid
        if name <> "" then
            at = -1
            for i = 0 to unused.Count() - 1
                if unused[i] = name then at = i
            end for
            if at < 0 then return invalid
            unused.Delete(at)
        end if
        layout.Push(name)
    end for
    return layout
end function

' A whole number, zero or more.
function dfIsCount(v as Dynamic) as Boolean
    t = Type(v)
    if t <> "roInt" and t <> "roInteger" and t <> "Integer" and t <> "roLongInteger" and t <> "LongInteger" then return false
    return v >= 0
end function

function dfCap(v as Dynamic) as Integer
    if v > 999 then return 999
    return v
end function
