sealed class HomeLinkDisplay : BackgroundService
{
    public volatile string Status = "Starting";

    public static string ReadKey()
    {
        var key = File.ReadAllText(@"C:\Program Files\HomeLab\MonitorRemote\remote.key").Trim();
        if (key.Length != 64) throw new InvalidDataException("Invalid remote key");
        return key;
    }

    protected override async Task ExecuteAsync(CancellationToken stop)
    {
        await Task.Yield();
        while (!stop.IsCancellationRequested)
        {
            try
            {
                await Serve(false, stop);
                Status = "Listener stopped";
            }
            catch (OperationCanceledException) when (stop.IsCancellationRequested) { return; }
            catch (Exception ex)
            {
                Status = ex switch
                {
                    FileNotFoundException or DirectoryNotFoundException => "Missing display key",
                    InvalidDataException => "Invalid display key",
                    UnauthorizedAccessException => "Access denied reading display configuration",
                    IOException { InnerException: Microsoft.AspNetCore.Connections.AddressInUseException } => "Display port 28896 in use",
                    _ => "Display listener failed: " + ex.GetType().Name
                };
            }
            await Task.Delay(TimeSpan.FromSeconds(30), stop);
        }
    }

    public async Task Serve(bool probe, CancellationToken stop)
    {
        var key = probe ? Convert.ToHexString(System.Security.Cryptography.RandomNumberGenerator.GetBytes(32)) : ReadKey();
        var builder = WebApplication.CreateSlimBuilder();
        builder.Logging.ClearProviders();
        builder.WebHost.UseUrls(probe ? "http://127.0.0.1:0" : "http://127.0.0.1:28896");
        await using var app = builder.Build();
        DisplayState? state = null;
        app.Use(async (context, next) =>
        {
            if (context.Request.Headers.Authorization != "Bearer " + key)
            {
                context.Response.StatusCode = 401;
                return;
            }
            if (state == null)
            {
                context.Response.StatusCode = 503;
                return;
            }
            context.Response.Headers.CacheControl = "no-store";
            await next();
        });
        app.MapGet("/", () => Results.Text("Ready"));
        app.MapGet("/status", () => state!.Snapshot(0));
        if (!probe)
        {
            app.MapPost("/off", () => state!.SetPower(false));
            app.MapPost("/on", () => state!.SetPower(true));
        }

        // Only the bound listener may subscribe to the case button.
        await app.StartAsync(stop);
        try
        {
            state = new DisplayState(probe);
            Status = "Ready";
            if (!probe)
            {
                await app.WaitForShutdownAsync(stop);
                return;
            }
            using var client = new HttpClient(new HttpClientHandler { UseProxy = false }) { BaseAddress = new Uri(app.Urls.Single()) };
            if ((int)(await client.GetAsync("/status")).StatusCode != 401) throw new Exception("Expected authentication");
            client.DefaultRequestHeaders.Authorization = new("Bearer", key);
            await Task.Delay(800);
            Console.WriteLine(await client.GetStringAsync("/status"));
        }
        finally
        {
            Status = "Stopping";
            try { await app.StopAsync(); }
            finally { state?.Dispose(); }
        }
    }
}
