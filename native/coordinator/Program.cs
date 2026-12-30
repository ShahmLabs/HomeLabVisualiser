if (args is ["--editor-boot"])
{
    // A logon trigger can arrive after the desktop has taken over. No boot work remains.
    if (SessionRecovery.SessionRunning()) return;
    using var process = System.Diagnostics.Process.GetCurrentProcess();
    using var user = System.Security.Principal.WindowsIdentity.GetCurrent();
    if (process.SessionId != 0 || new System.Security.Principal.WindowsPrincipal(user)
        .IsInRole(System.Security.Principal.WindowsBuiltInRole.Administrator))
        Environment.ExitCode = 2;
    else
        await new SessionRecovery().WatchEditor(CancellationToken.None, boot: true);
    return;
}
if (args is ["--cache" or "--cache-demand" or "--cache-check" or "--docker-cache"])
{
    Environment.ExitCode = CacheRelief.Run(args[0]);
    return;
}
if (args.Contains("--check-session"))
{
    Environment.ExitCode = await SessionRecovery.Check();
    return;
}
var probe = args.Contains("--probe");
if (!probe && !args.Contains("--with-monitor"))
{
    await new Coordinator().Run(args.Contains("--once"), CancellationToken.None);
    return;
}
if (args.Contains("--check-config"))
{
    if (!probe) HomeLinkDisplay.ReadKey();
    return;
}
if (probe)
{
    await new HomeLinkDisplay().Serve(true, CancellationToken.None);
    return;
}

var builder = Host.CreateApplicationBuilder();
bool session = args.Contains("--session-owner");
if (session) builder.Services.AddSingleton<SessionRecovery>();
builder.Services.AddSingleton<HomeLinkDisplay>();
// Acquire the inventory lease before a second instance can launch recovery jobs.
builder.Services.AddHostedService<Coordinator>();
if (session) builder.Services.AddHostedService(sp => sp.GetRequiredService<SessionRecovery>());
builder.Services.AddHostedService(sp => sp.GetRequiredService<HomeLinkDisplay>());
await builder.Build().RunAsync();
