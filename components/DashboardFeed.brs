' Reads a reply from your own dashboard feed (docs/dashboard-feed.md). Returns only what the two
' cards draw, checked and trimmed, or invalid if any part of it is missing or not as described.
function dfRead(body as String) as Dynamic
    if body = "" or Len(body) > 65536 then return invalid
    reply = ParseJson(body)
    if Type(reply) <> "roAssociativeArray" then return invalid
    todos = reply.todos
    agents = reply.agents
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
        todos: { open: dfCap(todos.open), done: dfCap(todos.done), items: items },
        agents: { connected: dfCap(agents.connected), working: dfCap(agents.working), waiting: dfCap(agents.waiting) }
    }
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
