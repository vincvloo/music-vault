# Tests and builds the code in dev/, then installs it in app/program. app/data is never touched.
param([string]$App)      # another folder, to try an install without touching yours
$ErrorActionPreference = 'Stop'
$dev = Split-Path $PSScriptRoot
$menu = @()
if (-not $App) {
    $App = Join-Path (Split-Path $dev) 'app'
    $menu = @([Environment]::GetFolderPath('Programs'))
}
$program = Join-Path $app 'program'
$build = Join-Path $dev 'build'

function Invoke-Step($label, [scriptblock]$run) {
    Write-Host "== $label"
    & $run
    if ($LASTEXITCODE -ne 0) { throw "$label failed. The app was not finished updating." }
}

function Assert-Closed {
    $running = Get-Process | Where-Object { $_.Path -and $_.Path.StartsWith("$program\", 'OrdinalIgnoreCase') }
    if ($running) { throw 'Music Vault is running. Choose Quit on its icon near the clock (or close its black window), then run this again.' }
}

try {
    Assert-Closed
    if (Test-Path $build) { Remove-Item $build -Recurse -Force }
    Push-Location (Join-Path $dev 'backend')
    Invoke-Step 'Tests' { uv run --locked pytest -q }
    Invoke-Step 'Package' { uv build --wheel --quiet --out-dir $build }
    Invoke-Step 'Dependencies' { uv export --locked --no-dev --no-emit-project --quiet --output-file "$build\requirements.txt" | Out-Null }
    Pop-Location
    Push-Location (Join-Path $dev 'frontend')
    if (-not (Test-Path node_modules)) { Invoke-Step 'Web packages' { npm ci } }
    Invoke-Step 'Web app' { npm run build }
    Pop-Location

    # Everything is built: only now change the app.
    Assert-Closed
    New-Item -ItemType Directory -Force $program, "$app\data" | Out-Null
    $python = "$program\python"
    Invoke-Step 'Python' { uv venv --clear --quiet --python 3.13 $python }
    Invoke-Step 'Install dependencies' { uv pip install --quiet --python $python --require-hashes -r "$build\requirements.txt" }
    Invoke-Step 'Install Music Vault' { uv pip install --quiet --python $python --no-deps (Get-Item "$build\*.whl").FullName }
    if (Test-Path "$program\web") { Remove-Item "$program\web" -Recurse -Force }
    Copy-Item "$dev\frontend\dist" "$program\web" -Recurse
    Copy-Item "$PSScriptRoot\vault.cmd" $app -Force
    # Older versions started from a terminal.
    if (Test-Path "$app\Music Vault.cmd") { Remove-Item "$app\Music Vault.cmd" }
    $shell = New-Object -ComObject WScript.Shell
    foreach ($folder in @($app) + $menu) {
        $link = $shell.CreateShortcut("$folder\Music Vault.lnk")
        $link.TargetPath = "$python\Scripts\vault-app.exe"
        $link.WorkingDirectory = $app
        $link.IconLocation = "$python\Lib\site-packages\vault\assets\icon.ico"
        $link.Description = 'Your music, your memories, on your own PC'
        $link.Save()
    }
    Remove-Item $build -Recurse -Force
    Write-Host "Done. Start Music Vault from the Start menu, or with the shortcut in $app"
} catch {
    Write-Host $_ -ForegroundColor Red
    exit 1
}
