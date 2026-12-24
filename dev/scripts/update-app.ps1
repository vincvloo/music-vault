# Tests and builds the code in dev/, then installs it in app/program. app/data is never touched,
# except update.json (where the update is), which the app's Settings page shows.
param(
    [string]$App,         # another folder, to try an install without touching yours
    [switch]$Restart      # started from the app: it closes when asked, and is opened again after
)
$ErrorActionPreference = 'Stop'
$dev = Split-Path $PSScriptRoot
$home_app = Join-Path (Split-Path $dev) 'app'
if (-not $App) { $App = $home_app }
$menu = @()
if ([IO.Path]::GetFullPath($App).TrimEnd('\') -eq [IO.Path]::GetFullPath($home_app)) {
    $menu = @([Environment]::GetFolderPath('Programs'))
}
$program = Join-Path $App 'program'
$previous = Join-Path $App 'program.previous'
$build = Join-Path $dev 'build'
$closed = $false

function Set-State($state, $message = '') {
    if (-not $Restart) { return }
    $json = @{ state = $state; message = $message } | ConvertTo-Json -Compress
    [IO.File]::WriteAllText("$App\data\update.json", $json)
}

function Invoke-Step($label, [scriptblock]$run) {
    Write-Host "== $label"
    & $run
    if ($LASTEXITCODE -ne 0) { throw "$label failed." }
}

function Get-Running {
    Get-Process | Where-Object { $_.Path -and $_.Path.StartsWith("$program\", 'OrdinalIgnoreCase') }
}

function Assert-Closed($seconds = 0) {
    for ($i = 0; $i -lt $seconds -and (Get-Running); $i++) { Start-Sleep 1 }
    if (Get-Running) { throw 'Music Vault is still running. Choose Quit on its icon near the clock (or close its black window), then try again.' }
}

function Start-App {
    $exe = "$program\python\Scripts\vault-app.exe"
    if ($Restart -and (Test-Path $exe)) { Start-Process $exe '--background' -WorkingDirectory $App }
}

try {
    if (-not $Restart) { Assert-Closed }
    $at = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
    if (Test-Path $build) { Remove-Item $build -Recurse -Force }
    Set-State 'testing'
    Push-Location (Join-Path $dev 'backend')
    Invoke-Step 'Tests' { uv run --locked pytest -q }
    Set-State 'building'
    Invoke-Step 'Package' { uv build --wheel --quiet --out-dir $build }
    Invoke-Step 'Dependencies' { uv export --locked --no-dev --no-emit-project --quiet --output-file "$build\requirements.txt" | Out-Null }
    Pop-Location
    Push-Location (Join-Path $dev 'frontend')
    if (-not (Test-Path node_modules)) { Invoke-Step 'Web packages' { npm ci } }
    Invoke-Step 'Web app' { npm run build }
    Pop-Location

    # Everything is built: only now change the app, keeping the version before until the new one is in.
    Set-State 'closing'
    if ($Restart) { Assert-Closed 60 } else { Assert-Closed }
    $closed = $true
    Set-State 'installing'
    New-Item -ItemType Directory -Force "$App\data" | Out-Null
    if (Test-Path $program) {
        if (Test-Path $previous) { Remove-Item $previous -Recurse -Force }
        Move-Item $program $previous
    }
    New-Item -ItemType Directory -Force $program | Out-Null
    $python = "$program\python"
    Invoke-Step 'Python' { uv venv --clear --quiet --python 3.13 $python }
    Invoke-Step 'Install dependencies' { uv pip install --quiet --python $python --require-hashes -r "$build\requirements.txt" }
    Invoke-Step 'Install Music Vault' { uv pip install --quiet --python $python --no-deps (Get-Item "$build\*.whl").FullName }
    Copy-Item "$dev\frontend\dist" "$program\web" -Recurse
    [IO.File]::WriteAllText("$program\installed.json", (@{ dev = $dev; at = $at } | ConvertTo-Json -Compress))
    Copy-Item "$PSScriptRoot\vault.cmd" $App -Force
    # Older versions started from a terminal.
    if (Test-Path "$App\Music Vault.cmd") { Remove-Item "$App\Music Vault.cmd" }
    $shell = New-Object -ComObject WScript.Shell
    foreach ($folder in @($App) + $menu) {
        $link = $shell.CreateShortcut("$folder\Music Vault.lnk")
        $link.TargetPath = "$python\Scripts\vault-app.exe"
        $link.WorkingDirectory = $App
        $link.IconLocation = "$python\Lib\site-packages\vault\assets\icon.ico"
        $link.Description = 'Your music, your memories, on your own PC'
        $link.Save()
    }
} catch {
    $why = "$_"
    Write-Host $why -ForegroundColor Red
    if ($closed -and (Test-Path $previous)) {
        try {
            if (Test-Path $program) { Remove-Item $program -Recurse -Force }
            Move-Item $previous $program
            $why += ' The version you had is back.'
        } catch { $why += " The version you had is in $previous." }
    }
    Set-State 'failed' $why
    if ($closed) { Start-App }
    exit 1
}
Set-State 'done'
Start-App
# Leftovers: not worth failing a finished update for.
Remove-Item $build, $previous -Recurse -Force -ErrorAction SilentlyContinue
Write-Host "Done. Start Music Vault from the Start menu, or with the shortcut in $App"
exit 0
