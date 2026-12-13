param(
    [Parameter(Mandatory=$true)][string]$User,
    [ValidateSet('CreateUser','ConfigureAccount','Full','Delta','Potential','PotentialDelta','Review','Manual','Combined','Product','ProductDelta')]
    [string]$Action = 'Full',
    [string]$Account = 'primary',
    [int]$Year = (Get-Date).Year,
    [string]$Mailbox,
    [string[]]$Options = @(),
    [switch]$ResumePending,
    [switch]$RefreshBase,
    [switch]$Plan,
    [string]$DiscoveryFloor,
    [string]$ScheduledPrivateRoot,
    [string]$ScheduledRegistryRoot
)
$ErrorActionPreference = 'Stop'
if ($Action -eq 'Product' -and -not $PSBoundParameters.ContainsKey('Year')) {
    throw 'Product requires an explicit -Year'
}
if ($Action -eq 'ProductDelta' -and ($PSBoundParameters.ContainsKey('Year') -or
        ($PSBoundParameters.ContainsKey('Account') -and -not $DiscoveryFloor) -or
        $Options.Count -or $ResumePending -or $RefreshBase -or $Mailbox)) {
    throw 'ProductDelta accepts -User, -Plan and -DiscoveryFloor with optional -Account'
}
if (($Plan -or $DiscoveryFloor) -and $Action -ne 'ProductDelta') {
    throw '-Plan and -DiscoveryFloor are ProductDelta options; standalone workflows retain -Options'
}
if ($Action -eq 'Product' -and ($Options -match '^--(user|mode|year|account)(=|$)')) {
    throw 'Product scope must use the named launcher parameters'
}
$scheduled = $PSBoundParameters.ContainsKey('ScheduledPrivateRoot') -or $PSBoundParameters.ContainsKey('ScheduledRegistryRoot')
if ($scheduled -and ($Action -ne 'ProductDelta' -or $Plan -or $DiscoveryFloor -or
        [string]::IsNullOrWhiteSpace($ScheduledPrivateRoot) -or [string]::IsNullOrWhiteSpace($ScheduledRegistryRoot))) {
    throw 'Scheduled ProductDelta requires both runtime roots and no Plan or discovery-floor override.'
}
$project = Split-Path -Parent $PSScriptRoot
$python = Join-Path $project '.venv\Scripts\python.exe'
$manifest = Get-Content -LiteralPath (Join-Path $project 'production-source-manifest.json') -Raw | ConvertFrom-Json
foreach ($entry in $manifest.PSObject.Properties) {
    $path = Join-Path $project $entry.Name
    $hash = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($hash -ne $entry.Value) { throw "Installed source changed: $($entry.Name)" }
}
$cli = @('-u', '-B', '-m', 'src.main', '--user', $User)
$source = @('--account', $Account, '--year', "$Year")
switch ($Action) {
    CreateUser       { $cli += @('--mode', 'create-user') }
    ConfigureAccount { $cli += @('--mode', 'configure-account', '--account', $Account, '--mailbox', $Mailbox) }
    Full             { $cli += @('--mode', 'full') + $source }
    Delta            { $cli += @('--mode', 'sync', '--delta') + $source }
    Potential        { $cli += @('--mode', 'potential-receipts') + $source }
    PotentialDelta   { $cli += @('--mode', 'potential-receipts', '--delta') + $source }
    Manual           { $cli += @('--mode', 'manual', '--year', "$Year") }
    Combined         { $cli += @('--mode', 'combined', '--year', "$Year") }
    Product          { $cli += @('--mode', 'product', '--year', "$Year") }
    ProductDelta     {
        $cli += @('--mode', 'product-delta')
        if ($PSBoundParameters.ContainsKey('Account')) { $cli += @('--account', $Account) }
    }
    Review           { $cli += @('--mode', 'identifier-review') + $source }
}
if ($ResumePending) { $cli += '--resume-pending' }
if ($RefreshBase) { $cli += '--refresh-base' }
if ($Plan) { $cli += '--plan' }
if ($DiscoveryFloor) { $cli += @('--discovery-floor', $DiscoveryFloor) }
Push-Location $project
try {
    if ($scheduled) {
        & $python -u -B -m src.product $User $ScheduledPrivateRoot $ScheduledRegistryRoot
        exit $LASTEXITCODE
    }
    & $python @cli @Options
    if ($Action -in @('Product', 'ProductDelta')) { exit $LASTEXITCODE }
    if ($LASTEXITCODE -ne 0) { throw 'Donation Receipts did not complete' }
} finally { Pop-Location }
