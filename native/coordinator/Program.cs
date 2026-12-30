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
var key = probe ? Convert.ToHexString(System.Security.Cryptography.RandomNumberGenerator.GetBytes(32))
    : File.ReadAllText(@"C:\Program Files\HomeLab\MonitorRemote\remote.key").Trim();
if (key.Length != 64) throw new InvalidDataException("Invalid remote key");
if (args.Contains("--check-config")) return;
var builder = WebApplication.CreateSlimBuilder();
builder.WebHost.UseUrls(probe ? "http://127.0.0.1:0" : "http://127.0.0.1:28896");
if (!probe)
{
    bool session = args.Contains("--session-owner");
    if (session) builder.Services.AddSingleton<SessionRecovery>();
    // Acquire the inventory lease before a second instance can launch recovery jobs.
    builder.Services.AddHostedService<Coordinator>();
    if (session) builder.Services.AddHostedService(sp => sp.GetRequiredService<SessionRecovery>());
}
var app = builder.Build();
using var state = new DisplayState(probe);
const string apk = @"D:\AI\MonitorRemote\release\MonitorRemote.apk";
app.Use(async (context, next) =>
{
    if (context.Request.Headers.Authorization != "Bearer " + key)
    {
        context.Response.StatusCode = 401;
        return;
    }
    context.Response.Headers.CacheControl = "no-store";
    await next();
});
app.MapGet("/", () => Results.Text("Ready"));
app.MapGet("/status", () => state.Snapshot(ReleaseVersion()));
app.MapGet("/app.apk", () => File.Exists(apk)
    ? Results.File(apk, "application/vnd.android.package-archive") : Results.NotFound());
if (probe)
{
    await app.StartAsync();
    try
    {
        using var client = new HttpClient(new HttpClientHandler { UseProxy = false }) { BaseAddress = new Uri(app.Urls.Single()) };
        if ((int)(await client.GetAsync("/status")).StatusCode != 401) throw new Exception("Expected authentication");
        client.DefaultRequestHeaders.Authorization = new("Bearer", key);
        await Task.Delay(800);
        Console.WriteLine(await client.GetStringAsync("/status"));
    }
    finally { await app.StopAsync(); }
    return;
}
app.MapPost("/off", () => state.SetPower(false));
app.MapPost("/on", () => state.SetPower(true));
app.Run();

static int ReleaseVersion()
{
    try
    {
        return File.Exists(apk) && int.TryParse(File.ReadAllText(apk + ".version"), out var code) ? code : 0;
    }
    catch (IOException) { return 0; }
    catch (UnauthorizedAccessException) { return 0; }
}
