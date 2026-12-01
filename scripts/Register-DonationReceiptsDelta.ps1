param(
    [Parameter(Mandatory=$true)][ValidatePattern('^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$')][string]$User,
    [ValidatePattern('^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$')][string]$Account = 'primary',
    [datetime]$At = '09:00',
    [switch]$ProductDelta,
    [string]$PrivateRoot,
    [string]$RegistryRoot
)
$ErrorActionPreference = 'Stop'
function ConvertTo-ScheduledRoot([string]$Path) {
    if ($Path -notmatch '^(?:[A-Za-z]:[\\/]|\\\\[^\\/]+\\[^\\/]+)' -or $Path -match '^\\\\[?.]\\' -or $Path -match '["\x00-\x1f]') {
        throw 'Specify an absolute Windows runtime or registry path.'
    }
    # Pass opaque UTF-8 tokens through Task Scheduler and PowerShell argument handling.
    return [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes([IO.Path]::GetFullPath($Path)))
}

$project = Split-Path -Parent $PSScriptRoot
$launcher = Join-Path $PSScriptRoot 'Run-DonationReceipts.ps1'
$name = "DonationReceipts-$User-$Account-Delta"
$arguments = "-NoProfile -File `"$launcher`" -User $User -Account $Account -Action Delta"
if (-not $ProductDelta -and ($PSBoundParameters.ContainsKey('PrivateRoot') -or $PSBoundParameters.ContainsKey('RegistryRoot'))) {
    throw 'Root overrides require ProductDelta task preparation.'
}
if ($ProductDelta) {
    if ($PSBoundParameters.ContainsKey('Account') -or -not $PSBoundParameters.ContainsKey('At')) {
        throw 'Prepare a ProductDelta task with -User and an explicitly chosen -At'
    }
    $name = "DonationReceipts-$($User.ToLowerInvariant())-ProductDelta"
    if (-not $PSBoundParameters.ContainsKey('PrivateRoot')) {
        $PrivateRoot = if ($null -ne $env:DONATION_RECEIPTS_PRIVATE_ROOT) { $env:DONATION_RECEIPTS_PRIVATE_ROOT }
            else { Join-Path $project 'runtime' }
    }
    if (-not $PSBoundParameters.ContainsKey('RegistryRoot')) {
        $RegistryRoot = if ($null -ne $env:DONATION_RECEIPTS_REGISTRY_ROOT) { $env:DONATION_RECEIPTS_REGISTRY_ROOT }
            else { Join-Path $env:LOCALAPPDATA 'DonationReceiptsRuntime\registry' }
    }
    $privateArgument = ConvertTo-ScheduledRoot $PrivateRoot
    $registryArgument = ConvertTo-ScheduledRoot $RegistryRoot
    $arguments = "-NoProfile -File `"$launcher`" -User $User -Action ProductDelta -ScheduledPrivateRoot $privateArgument -ScheduledRegistryRoot $registryArgument"
}
$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $arguments -WorkingDirectory $project
$trigger = New-ScheduledTaskTrigger -Daily -At $At
$batterySettings = @{}
if ($ProductDelta) {
    $batterySettings.AllowStartIfOnBatteries = $true
    $batterySettings.DontStopIfGoingOnBatteries = $true
}
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable @batterySettings
if ($ProductDelta) {
    $identity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
    $principal = New-ScheduledTaskPrincipal -UserId $identity -LogonType Interactive -RunLevel Limited
    $definition = New-ScheduledTask -Action $action -Trigger $trigger -Settings $settings -Principal $principal
    [pscustomobject]@{ TaskName = $name; Definition = $definition }
    return
}
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings -RunLevel Limited
