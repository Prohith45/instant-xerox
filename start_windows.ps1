# Start each morning; closing this run stops its Cloudflare tunnel too.
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

function Find-Tool([string]$Name) {
    $command = Get-Command $Name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($command) { return $command.Source }
    $paths = @(
        (Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Links\$Name"),
        (Join-Path $env:LOCALAPPDATA "SumatraPDF\$Name"),
        (Join-Path $env:ProgramFiles "SumatraPDF\$Name"),
        (Join-Path $env:ProgramFiles "cloudflared\$Name"),
        (Join-Path $env:ProgramFiles "Cloudflare\$Name")
    )
    if (${env:ProgramFiles(x86)}) {
        $paths += Join-Path ${env:ProgramFiles(x86)} "SumatraPDF\$Name"
        $paths += Join-Path ${env:ProgramFiles(x86)} "cloudflared\$Name"
    }
    foreach ($path in $paths) {
        if (Test-Path -LiteralPath $path -PathType Leaf) { return $path }
    }
    if ($Name -in @('SumatraPDF.exe', 'cloudflared.exe')) {
        $packages = Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Packages'
        $packageFilter = 'Cloudflare.cloudflared_*'
        if ($Name -eq 'SumatraPDF.exe') { $packageFilter = 'SumatraPDF.SumatraPDF_*' }
        $package = Get-ChildItem -Path $packages -Directory -Filter $packageFilter -ErrorAction SilentlyContinue
        foreach ($directory in $package) {
            $binary = Get-ChildItem -LiteralPath $directory.FullName -Filter $Name -File -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
            if ($binary) { return $binary.FullName }
        }
    }
    return $null
}

function Read-LiveLog([string]$LogPath) {
    $stream = $null
    $reader = $null
    try {
        $stream = [System.IO.FileStream]::new($LogPath, [System.IO.FileMode]::Open, [System.IO.FileAccess]::Read, [System.IO.FileShare]::ReadWrite)
        $reader = [System.IO.StreamReader]::new($stream)
        return $reader.ReadToEnd()
    } catch [System.IO.IOException] {
        # The file may not exist yet or may be briefly locked while it is opened.
        # Return no content and retry on the next tunnel polling cycle.
        return ''
    } finally {
        if ($null -ne $reader) { $reader.Dispose() }
        elseif ($null -ne $stream) { $stream.Dispose() }
    }
}

$tunnel = $null
$previousBaseUrl = $env:PUBLIC_BASE_URL
$previousSumatra = $env:SUMATRA_PDF_PATH
$exitCode = 0
Push-Location -LiteralPath $PSScriptRoot
try {
    $venvPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $venvPython)) { throw 'Run .\setup_windows.ps1 first to create the Windows virtual environment.' }
    $cloudflared = Find-Tool 'cloudflared.exe'
    if (-not $cloudflared) { throw 'cloudflared.exe is missing. Run .\setup_windows.ps1.' }
    if (-not $env:SUMATRA_PDF_PATH -or -not (Test-Path -LiteralPath $env:SUMATRA_PDF_PATH -PathType Leaf)) {
        $env:SUMATRA_PDF_PATH = Find-Tool 'SumatraPDF.exe'
    }
    if (-not $env:SUMATRA_PDF_PATH) { throw 'SumatraPDF.exe is missing. Run .\setup_windows.ps1.' }

    # Fail instead of connecting a tunnel to some other application on port 8000.
    $listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Any, 8000)
    try { $listener.Start() }
    catch { throw 'Port 8000 is already in use. Stop the previous server before running this script.' }
    finally { $listener.Stop() }

    $logDirectory = Join-Path ([System.IO.Path]::GetTempPath()) ('instant-xerox-' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $logDirectory | Out-Null
    $stdoutLog = Join-Path $logDirectory 'cloudflared.stdout.log'
    $stderrLog = Join-Path $logDirectory 'cloudflared.stderr.log'
    Write-Host 'Opening a Cloudflare tunnel (up to 90 seconds)...'
    $tunnel = Start-Process -FilePath $cloudflared -ArgumentList @('tunnel', '--url', 'http://localhost:8000') -PassThru -WindowStyle Hidden -RedirectStandardOutput $stdoutLog -RedirectStandardError $stderrLog
    $deadline = [DateTime]::UtcNow.AddSeconds(90)
    $publicUrl = $null
    while ([DateTime]::UtcNow -lt $deadline) {
        $tunnel.Refresh()
        if ($tunnel.HasExited) { throw "cloudflared exited before opening a tunnel. See $stderrLog" }
        $logText = ''
        foreach ($log in @($stdoutLog, $stderrLog)) {
            $logText += Read-LiveLog $log
        }
        $match = [regex]::Match($logText, 'https://[a-zA-Z0-9-]+\.trycloudflare\.com')
        if ($match.Success) { $publicUrl = $match.Value; break }
        Start-Sleep -Milliseconds 500
    }
    if (-not $publicUrl) { throw "No public tunnel URL appeared within 90 seconds. Check internet access. Logs: $logDirectory" }
    $env:PUBLIC_BASE_URL = $publicUrl

    Write-Host ''
    Write-Host 'Instant Xerox - Library PC' -ForegroundColor Green
    Write-Host "Student upload:     $publicUrl/"
    Write-Host "Kiosk:              $publicUrl/kiosk"
    Write-Host "Admin:              $publicUrl/admin"
    Write-Host "MacroDroid webhook: $publicUrl/api/webhook/macrodroid"
    Write-Host 'Local kiosk:        http://localhost:8000/kiosk'
    Write-Host 'Local admin:        http://localhost:8000/admin'
    Write-Host "SumatraPDF:         $env:SUMATRA_PDF_PATH"
    Write-Host "Tunnel logs:        $logDirectory"
    Write-Host 'Keep this window open. Press Ctrl+C to stop the server and tunnel.'
    Write-Host ''
    & $venvPython -m uvicorn main:app --host 0.0.0.0 --port 8000
    if ($LASTEXITCODE -ne 0) { throw "Uvicorn stopped with exit code $LASTEXITCODE." }
} catch {
    Write-Host "Startup/server error: $($_.Exception.Message)" -ForegroundColor Red
    $exitCode = 1
} finally {
    if ($null -ne $tunnel) {
        $tunnel.Refresh()
        if (-not $tunnel.HasExited) { Stop-Process -Id $tunnel.Id -Force -ErrorAction SilentlyContinue }
        $tunnel.Dispose()
    }
    $env:PUBLIC_BASE_URL = $previousBaseUrl
    $env:SUMATRA_PDF_PATH = $previousSumatra
    Pop-Location
}
exit $exitCode
