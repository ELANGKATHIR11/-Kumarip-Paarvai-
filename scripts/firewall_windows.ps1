# KKH-25 Local Host Firewall Hardening (Windows Defender Firewall)
# Run as Administrator. Blocks external LAN access to PostgreSQL (5432) and API (8000),
# keeping localhost (127.0.0.1) communication working for local dev / Docker.

$rules = @(
    @{ Name = "KKH25-Block-Postgres-Inbound"; Port = 5432 },
    @{ Name = "KKH25-Block-API-Direct-Inbound"; Port = 8000 }
)

foreach ($r in $rules) {
    Remove-NetFirewallRule -DisplayName $r.Name -ErrorAction SilentlyContinue
    New-NetFirewallRule `
        -DisplayName $r.Name `
        -Direction Inbound `
        -Action Block `
        -Protocol TCP `
        -LocalPort $r.Port `
        -Profile Any `
        -RemoteAddress Any | Out-Null
    Write-Host "Applied firewall rule: $($r.Name) (TCP $($r.Port) blocked externally)"
}
