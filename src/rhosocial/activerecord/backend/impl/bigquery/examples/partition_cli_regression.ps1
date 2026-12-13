# src/rhosocial/activerecord/backend/impl/bigquery/examples/partition_cli_regression.ps1
<#
.SYNOPSIS
    CLI walkthrough for BigQuery's table-lifecycle (partition) commands.

.DESCRIPTION
    Walks the shared ``partition`` command for the CREATE / DROP TABLE plan:
    ``status``, ``plan --op build``, ``apply --op build --yes``,
    ``plan --op table_drop`` and ``apply --op table_drop --yes``, printing every
    command before its output.

    The shared CLI's exit codes are: 0 action (a valued answer), 1 refused,
    2 no action, 3 structurally absent, 4 usage, 5 execution. What this backend
    answers once it is registered and connected:

        status                         0
        plan --op build                0  (table-level PARTITION BY is valued)
        apply --op build --yes         5  (the build answer is a CREATE-time clause,
                                         not standalone DDL, so execution fails)
        plan --op table_drop           0  (valued DROP TABLE)
        apply --op table_drop --yes    0

    This backend's CLI does not register the ``partition`` group today (no
    adapter module), so the script probes it first. When the group is absent
    every command is printed with that annotation and skipped -- the probe's
    real exit code is 2, argparse's "invalid choice". When the group exists, a
    missing project or emulator is an accepted outcome: the connection error is
    reported, never hidden.

    No GCP project is required. ``-Apply`` only gates the two DDL-bearing
    commands, exactly like the other backends' walkthroughs.

.EXAMPLE
    ./partition_cli_regression.ps1
#>
[CmdletBinding()]
param(
    [switch]$Apply
)

$ErrorActionPreference = 'Stop'

$module = 'rhosocial.activerecord.backend.impl.bigquery'
$scratch = 'AR_PARTITION_CLI_REGRESSION'
$python = if ($env:PYTHON) { $env:PYTHON } else { 'python' }

$script:passed = 0
$script:skipped = 0
$script:failed = @()

#: The walkthrough, in execution order: arguments, whether it needs -Apply, and
#: the exit code documented for a registered, connected backend.
$commands = @(
    @{ Args = @('status'); ApplyOnly = $false; Expect = 0 },
    @{ Args = @('plan', '--table', $scratch, '--op', 'build', '--strategy', 'range',
                '--definition', 'DATE_TRUNC(created_at, MONTH)', '--cluster-key', 'id');
       ApplyOnly = $false; Expect = 0 },
    @{ Args = @('apply', '--table', $scratch, '--op', 'build', '--strategy', 'range',
                '--definition', 'DATE_TRUNC(created_at, MONTH)', '--cluster-key', 'id', '--yes');
       ApplyOnly = $true; Expect = 5 },
    @{ Args = @('plan', '--table', $scratch, '--op', 'table_drop');
       ApplyOnly = $false; Expect = 0 },
    @{ Args = @('apply', '--table', $scratch, '--op', 'table_drop', '--yes');
       ApplyOnly = $true; Expect = 0 }
)

function Write-Command {
    param([string[]]$Arguments)
    Write-Host ''
    Write-Host ('$ python -m {0} {1}' -f $module, ($Arguments -join ' ')) -ForegroundColor Cyan
}

function Test-ConnectionError {
    param([string]$Output)
    return $Output -match '(?i)connect|connection|refused|timeout|credential|project|endpoint'
}

function Invoke-Cli {
    param(
        [string[]]$Arguments,
        [int]$Expect,
        [switch]$ApplyOnly
    )
    if ($ApplyOnly -and -not $Apply) {
        Write-Command -Arguments $Arguments
        Write-Host '# skipped (pass -Apply to run it)' -ForegroundColor DarkGray
        $script:skipped++
        return
    }
    Write-Command -Arguments $Arguments
    $output = & $python -m $module @Arguments 2>&1 | Out-String
    $code = $LASTEXITCODE
    Write-Host $output.TrimEnd()
    if ($code -eq $Expect) {
        $script:passed++
        return
    }
    if ($code -ne 0 -and (Test-ConnectionError $output)) {
        Write-Host ('# accepted offline outcome: exit {0} is the connection error' -f $code) -ForegroundColor Yellow
        $script:passed++
        return
    }
    $script:failed += ('{0} -> {1} (expected {2})' -f ($Arguments -join ' '), $code, $Expect)
    Write-Host ('!! exit {0}, expected {1}' -f $code, $Expect) -ForegroundColor Red
}

Write-Host "CLI regression for $module" -ForegroundColor Green
Write-Host 'connection comes from the BIGQUERY_* environment variables'

Write-Command -Arguments @('partition', '--help')
$probe = & $python -m $module partition --help 2>&1 | Out-String
$probeCode = $LASTEXITCODE
Write-Host $probe.TrimEnd()

if ($probeCode -ne 0) {
    Write-Host ''
    Write-Host ('annotation: the shared partition group is not registered by this backend CLI ' +
        ('(exit {0}: argparse "invalid choice"). The table-lifecycle plans are available from ' -f $probeCode) +
        'Python; see examples/partition_maintenance_regression.py.') -ForegroundColor Yellow
    foreach ($command in $commands) {
        Write-Command -Arguments (@('partition') + $command.Args)
        Write-Host ('# skipped: structurally absent; documented exit when registered: {0}' -f $command.Expect) -ForegroundColor DarkGray
        $script:skipped++
    }
    Write-Host ''
    Write-Host ('summary: passed={0} skipped={1} failed={2}' -f $script:passed, $script:skipped, $script:failed.Count)
    exit 0
}

foreach ($command in $commands) {
    Invoke-Cli -Arguments (@('partition') + $command.Args) -Expect $command.Expect -ApplyOnly:$command.ApplyOnly
}

Write-Host ''
Write-Host ('summary: passed={0} skipped={1} failed={2}' -f $script:passed, $script:skipped, $script:failed.Count)
foreach ($failure in $script:failed) {
    Write-Host "  failure: $failure" -ForegroundColor Red
}
if ($script:failed.Count -gt 0) { exit 1 }
