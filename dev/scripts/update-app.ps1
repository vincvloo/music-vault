# Tests and builds the code in dev/, then installs it in app/program. app/data is never touched.
$ErrorActionPreference = 'Stop'
$dev = Split-Path $PSScriptRoot
$app = Join-Path (Split-Path $dev) 'app'
$program = Join-Path $app 'program'
$build = Join-Path $dev 'build'

function Invoke-Step($label, [scriptblock]$run) {
    Write-Host "== $label"
    & $run
    if ($LASTEXITCODE -ne 0) { throw "$label failed. The app was not finished updating." }
}

function Assert-Closed {
    $running = Get-Process | Where-Object { $_.Path -and $_.Path.StartsWith("$program\", 'OrdinalIgnoreCase') }
    if ($running) { throw 'Music Vault is running. Close its window, then run this again.' }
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
    Copy-Item "$PSScriptRoot\vault.cmd", "$PSScriptRoot\Music Vault.cmd" $app -Force
    Remove-Item $build -Recurse -Force
    Write-Host "Done. Start it with: $app\Music Vault.cmd"
} catch {
    Write-Host $_ -ForegroundColor Red
    exit 1
}
