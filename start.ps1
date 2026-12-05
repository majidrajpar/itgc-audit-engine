$ErrorActionPreference = "Stop"
Write-Host "Building and starting ITGC Audit Engine..."
docker compose up -d --build

Write-Host "Waiting for http://localhost:8000 ..."
for ($i = 0; $i -lt 30; $i++) {
    try {
        $resp = Invoke-WebRequest -Uri "http://localhost:8000/api/schema" -UseBasicParsing -TimeoutSec 2
        if ($resp.StatusCode -eq 200) {
            Write-Host "Server is ready. Opening browser..."
            Start-Process "http://localhost:8000"
            exit 0
        }
    } catch {
        Start-Sleep -Seconds 1
    }
}
Write-Warning "Server did not respond within 30s. Check 'docker compose logs'."
