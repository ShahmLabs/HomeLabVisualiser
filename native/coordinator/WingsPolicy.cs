// Wings is governed by CPU weight only. Keep independently chosen priorities intact.
internal static class WingsPolicy
{
    internal const string Monitor = "Task/Applications/AWAC/PterodactylGameMode";

    internal static async Task<string> Apply(string[][] rows, bool? gaming, HashSet<string> owned,
        Action save, Func<string[], Task<string>> docker, CancellationToken token)
    {
        var servers = rows.Where(row => row[5].Split(',').Contains("pterodactyl_nw")
            && !row[1].StartsWith("artex", StringComparison.OrdinalIgnoreCase)).ToArray();
        if (owned.RemoveWhere(id => !rows.Any(row => row[0] == id)) > 0) save();
        int failures = 0, active = 0;
        foreach (var row in servers)
        {
            var id = row[0];
            if (row[2] != "running") continue;
            active++;
            if (gaming is null || (!gaming.Value && !owned.Contains(id))) continue;
            token.ThrowIfCancellationRequested();
            try
            {
                var value = await docker(["inspect", "--format", "{{.HostConfig.CpuShares}}", id]);
                if (!int.TryParse(value.Trim(), out var current)) throw new InvalidDataException();
                if (owned.Contains(id))
                {
                    if (current == 256)
                    {
                        if (gaming.Value) continue;
                        // Docker uses 1024 for the default relative CPU weight.
                        await docker(["update", "--cpu-shares", "1024", id]);
                    }
                    owned.Remove(id);
                    save();
                }
                else if (gaming.Value && current is 0 or 1024)
                {
                    // Persist ownership first so a crash cannot leave an untracked throttle.
                    owned.Add(id);
                    save();
                    await docker(["update", "--cpu-shares", "256", id]);
                }
            }
            catch (Exception) when (!token.IsCancellationRequested) { failures++; }
        }
        if (failures != 0) throw new InvalidDataException($"Wings CPU policy failed on {failures} of {active} servers");
        if (active > 0 && gaming is null) throw new InvalidDataException("Wings CPU policy waiting for game status");
        return $"HLV CPU policy: {active} running, {owned.Count} managed";
    }
}
