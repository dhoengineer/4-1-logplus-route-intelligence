# Run 12 valid deadline experiments (2 scenarios x 6 sessions) and one
# intentional STOP-602 validation-negative test. Execute from project root.
$scenarioRoot = "data/samples/phase14_bekasi_pilot/phase14h4_deadline_stress_v2"
$runRoot = "reports/phase14h/deadline_stress_v2/optimizer_runs"
$optimizerScript = "scripts/run_phase14g_optimizer.py"
$sessions = @(
    "SHD-BKS-001",
    "SHD-BKS-002",
    "SHD-BKS-003",
    "SHD-BKS-004",
    "SHD-BKS-005",
    "SHD-BKS-006"
)
$validScenarios = @(
    "deadline_minus_15min_valid",
    "deadline_minus_30min_valid"
)

if (-not (Test-Path -LiteralPath $optimizerScript -PathType Leaf)) {
    throw "Optimizer script not found: $optimizerScript. Run this script from the project root."
}
foreach ($scenarioName in @($validScenarios) + @("deadline_invalid_STOP602")) {
    $scenarioPath = Join-Path $scenarioRoot $scenarioName
    if (-not (Test-Path -LiteralPath $scenarioPath -PathType Container)) {
        throw "Scenario input not found: $scenarioPath. Build the generator outputs first."
    }
}

$summaryPath = Join-Path $runRoot "full_experiment_summary.csv"
$combinedPath = Join-Path $runRoot "session_summary_combined.csv"
if ((Test-Path -LiteralPath $summaryPath) -or (Test-Path -LiteralPath $combinedPath)) {
    throw "Experiment summary already exists under $runRoot. Use a new run-root to avoid overwriting."
}

$plannedFolders = @()
foreach ($scenarioName in $validScenarios) {
    foreach ($session in $sessions) {
        $plannedFolders += Join-Path $runRoot "full_${scenarioName}_${session}"
    }
}
$plannedFolders += Join-Path $runRoot "validation_invalid_STOP602_SHD-BKS-006"
foreach ($folder in $plannedFolders) {
    if (Test-Path -LiteralPath $folder) {
        throw "Run output already exists and will not be overwritten: $folder"
    }
}

New-Item -ItemType Directory -Force -Path $runRoot | Out-Null
$results = [System.Collections.Generic.List[object]]::new()
$combinedRows = [System.Collections.Generic.List[object]]::new()

function Invoke-OptimizerRun {
    param(
        [string]$ScenarioName,
        [string]$InputDir,
        [string]$Session,
        [string]$OutputDir,
        [int]$ExpectedExitCode,
        [bool]$ExpectStop602Validation
    )

    New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null
    Write-Host "`n=================================================="
    Write-Host "Scenario: $ScenarioName | Session: $Session"
    Write-Host "Input: $InputDir"
    Write-Host "=================================================="

    # Keep every CLI token in its own array element. Resolve hashtable/path
    # values to strings before passing them to the native Python process.
    $pythonArgs = @(
        $optimizerScript,
        "--input-dir", [string]$InputDir,
        "--output-dir", [string]$OutputDir,
        "--session-id", [string]$Session,
        "--time-limit", "20",
        "--cost-scenario", "medium_100pct",
        "--waiting-cost-per-min", "150"
    )

    $output = & python @pythonArgs 2>&1
    $exitCode = $LASTEXITCODE
    $outputText = ($output | Out-String)
    $output | Set-Content -Path (Join-Path $OutputDir "console.log") -Encoding UTF8

    $sessionSummaryPath = Join-Path $OutputDir "phase14g_session_summary.csv"
    $hasSessionSummary = Test-Path -LiteralPath $sessionSummaryPath -PathType Leaf
    $stop602Match = $outputText -match "Time window STOP STOP-602 tidak feasible"

    if ($ExpectStop602Validation) {
        if (($exitCode -eq 1) -and $stop602Match -and (-not $hasSessionSummary)) {
            $check = "EXPECTED_STOP602_VALIDATION_REJECTION"
        } else {
            $check = "INVALID_TEST_REVIEW_REQUIRED"
        }
    } elseif (($exitCode -eq 0) -and $hasSessionSummary) {
        $check = "OPTIMIZER_COMPLETED"
        $rows = Import-Csv -LiteralPath $sessionSummaryPath
        foreach ($row in $rows) {
            $combinedRows.Add([PSCustomObject]@{
                scenario = $ScenarioName
                session_id = $row.session_id
                status = $row.status
                feasible = $row.feasible
                stops_total = $row.stops_total
                stops_served = $row.stops_served
                vehicles_used = $row.vehicles_used
                vehicle_shifts_used = $row.vehicle_shifts_used
                vehicle_ids_used = $row.vehicle_ids_used
                total_distance_km = $row.total_distance_km
                distance_cost_idr = $row.distance_cost_idr
                fixed_cost_idr = $row.fixed_cost_idr
                estimated_total_cost_idr = $row.estimated_total_cost_idr
                total_wait_min = $row.total_wait_min
                waiting_cost_idr = $row.waiting_cost_idr
                report_label = $row.report_label
            })
        }
    } else {
        $check = "CHECK_REQUIRED"
    }

    $results.Add([PSCustomObject]@{
        Scenario = $ScenarioName
        Session = $Session
        ExitCode = $exitCode
        ExpectedExitCode = $ExpectedExitCode
        Check = $check
        HasSessionSummary = $hasSessionSummary
        OutputFolder = $OutputDir
    })

    Write-Host "Exit code: $exitCode | Check: $check"
    if ($ExpectStop602Validation -or $exitCode -ne 0) {
        Write-Host $outputText
    }
}

# Twelve full-session runs on valid, slack-capped deadline datasets.
foreach ($scenarioName in $validScenarios) {
    $inputDir = Join-Path $scenarioRoot $scenarioName
    foreach ($session in $sessions) {
        $outputDir = Join-Path $runRoot "full_${scenarioName}_${session}"
        Invoke-OptimizerRun -ScenarioName $scenarioName -InputDir $inputDir `
            -Session $session -OutputDir $outputDir -ExpectedExitCode 0 `
            -ExpectStop602Validation $false
    }
}

# One intentionally invalid dataset: expected global validation rejection.
$invalidInput = Join-Path $scenarioRoot "deadline_invalid_STOP602"
$invalidOutput = Join-Path $runRoot "validation_invalid_STOP602_SHD-BKS-006"
Invoke-OptimizerRun -ScenarioName "deadline_invalid_STOP602" -InputDir $invalidInput `
    -Session "SHD-BKS-006" -OutputDir $invalidOutput -ExpectedExitCode 1 `
    -ExpectStop602Validation $true

$results | Export-Csv -LiteralPath $summaryPath -NoTypeInformation -Encoding UTF8
if ($combinedRows.Count -gt 0) {
    $combinedRows | Export-Csv -LiteralPath $combinedPath -NoTypeInformation -Encoding UTF8
}

Write-Host "`n================ RUN SUMMARY ================"
$results | Format-Table Scenario, Session, ExitCode, ExpectedExitCode, Check -AutoSize
Write-Host "Total runs: $($results.Count)"
Write-Host "Successful valid session summaries: $($combinedRows.Count)"
Write-Host "Summary: $summaryPath"
if ($combinedRows.Count -gt 0) {
    Write-Host "Combined session summaries: $combinedPath"
}
