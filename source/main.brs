' args holds launch parameters. ECP /launch/dev?weather=snow&day=0 previews a weather scene;
' /launch/dev?open=dash goes straight to the dashboard.
sub Main(args as Dynamic)
    screen = CreateObject("roSGScreen")
    port = CreateObject("roMessagePort")
    screen.setMessagePort(port)
    scene = screen.CreateScene("HomeScene")
    screen.show()
    if Type(args) = "roAssociativeArray" and (args.weather <> invalid or args.open <> invalid) then scene.launchArgs = args
    while true
        msg = wait(0, port)
        if type(msg) = "roSGScreenEvent" and msg.isScreenClosed() then return
    end while
end sub
