# Run once from Windows PowerShell 5.1 or PowerShell 7.
# Native command failures must be checked explicitly in Windows PowerShell.
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

function Find-Python {
    foreach ($name in @('py.exe', 'python.exe', 'python3.exe')) {
        $command = Get-Command $name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if (-not $command) { continue }
        $prefix = @()
        if ($name -eq 'py.exe') { $prefix = @('-3') }
        try {
            $version = & $command.Source @prefix -c 'import sys; print(sys.version.split()[0]); sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>$null
            if ($LASTEXITCODE -eq 0) {
                Write-Host "Using Python $version"
                return @{ Executable = $command.Source; Prefix = $prefix }
            }
        } catch { continue }
    }
    return $null
}

function Find-Tool([string]$Name) {
    $command = Get-Command $Name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($command) { return $command.Source }
    # WinGet can install per-user apps without updating this terminal's PATH.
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

function Invoke-Checked([string]$Executable, [string[]]$Arguments) {
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$Executable failed (exit code $LASTEXITCODE): $($Arguments -join ' ')"
    }
}

$previousDryRun = $env:PRINT_DRY_RUN
$exitCode = 0
Push-Location -LiteralPath $PSScriptRoot
try {
    $python = Find-Python
    if (-not $python) {
        Write-Host 'Python 3.11 or newer is required. Install it with:' -ForegroundColor Yellow
        Write-Host 'winget install --id Python.Python.3.11 -e --silent'
        throw 'After installing Python, reopen PowerShell and run .\setup_windows.ps1 again.'
    }

    foreach ($tool in @(
        @{ Name = 'SumatraPDF.exe'; Package = 'SumatraPDF.SumatraPDF' },
        @{ Name = 'cloudflared.exe'; Package = 'Cloudflare.cloudflared' }
    )) {
        $path = Find-Tool $tool.Name
        if (-not $path) {
            $winget = Get-Command winget.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
            if (-not $winget) {
                throw 'WinGet is missing. Install/update Microsoft App Installer from https://aka.ms/getwinget and rerun setup.'
            }
            Write-Host "Installing $($tool.Package)..."
            Invoke-Checked $winget.Source @('install', '--id', $tool.Package, '-e', '--silent', '--accept-package-agreements', '--accept-source-agreements', '--disable-interactivity')
            # Refresh PATH after installation, preserving paths specific to this terminal.
            $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User') + ';' + $env:Path
            $path = Find-Tool $tool.Name
            if (-not $path) { throw "Installed $($tool.Package), but $($tool.Name) could not be located. Reopen PowerShell and rerun setup." }
        }
        Write-Host "$($tool.Name): $path"
    }

    $venvDirectory = Join-Path $PSScriptRoot '.venv'
    $linuxBin = Join-Path $venvDirectory 'bin'
    $windowsPython = Join-Path $venvDirectory 'Scripts\python.exe'
    if ((Test-Path -LiteralPath $linuxBin -PathType Container) -and -not (Test-Path -LiteralPath $windowsPython -PathType Leaf)) {
        Write-Host 'Removing a copied Linux virtual environment before Windows setup...'
        Remove-Item -LiteralPath $venvDirectory -Recurse -Force
    }
    Write-Host 'Creating the Windows virtual environment...'
    Invoke-Checked $python.Executable ($python.Prefix + @('-m', 'venv', '.venv'))
    $venvPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    Invoke-Checked $venvPython @('-m', 'pip', 'install', '--upgrade', 'pip')
    Invoke-Checked $venvPython @('-m', 'pip', 'install', '-r', 'requirements.txt')

    Write-Host 'Verifying installation (dry run; no real printer jobs)...'
    $env:PRINT_DRY_RUN = '1'
    Invoke-Checked $venvPython @('-m', 'unittest', 'discover', '-s', 'tests', '-v')
    Write-Host 'Setup complete. Start each morning with .\start_windows.ps1' -ForegroundColor Green
} catch {
    Write-Host "Setup failed: $($_.Exception.Message)" -ForegroundColor Red
    $exitCode = 1
} finally {
    $env:PRINT_DRY_RUN = $previousDryRun
    Pop-Location
}
exit $exitCode
