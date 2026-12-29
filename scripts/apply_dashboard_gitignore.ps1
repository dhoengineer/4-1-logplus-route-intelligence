$ErrorActionPreference = "Stop"
$gitignore = Join-Path (Get-Location) ".gitignore"
$begin = "# BEGIN LOGPLUS DASHBOARD OUTPUTS"
$end = "# END LOGPLUS DASHBOARD OUTPUTS"
$block = @(
    $begin,
    "/reports/dashboard_runs/",
    $end
) -join [Environment]::NewLine

if (-not (Test-Path -LiteralPath $gitignore)) {
    throw ".gitignore tidak ditemukan di current directory. Jalankan dari root proyek."
}

$current = Get-Content -LiteralPath $gitignore -Raw
if ($current.Contains($begin) -and $current.Contains($end)) {
    Write-Host "Dashboard ignore rules already exist; no change made."
    exit 0
}

Add-Content -LiteralPath $gitignore -Value ("`r`n" + $block + "`r`n") -Encoding UTF8
Write-Host "Dashboard output ignore rule appended to .gitignore."
