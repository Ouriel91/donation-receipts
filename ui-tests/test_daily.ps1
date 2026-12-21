# In-memory ScheduledTasks substitutes. Never import or call the OS task cmdlets.
$ErrorActionPreference='Stop'
$env:DR_APP=$PSScriptRoot
$env:DR_PYTHON=(Get-Command powershell.exe).Source
$env:DR_NAME='DonationReceipts-UI-synthetic'
$env:DR_BIND='example'
$env:DR_AT='17:42'
$script:mock=$null
function Get-ScheduledTask { param($TaskName,$TaskPath) if ($script:mock) { $script:mock } }
function New-ScheduledTaskTrigger { param([switch]$Daily,$At) @{StartBoundary=$At;DaysInterval=1;Enabled=$true} }
function New-ScheduledTaskAction { param($Execute,$Argument,$WorkingDirectory) @{Execute=$Execute;Arguments=$Argument;WorkingDirectory=$WorkingDirectory} }
function New-ScheduledTaskPrincipal { param($UserId,$LogonType,$RunLevel) if ($LogonType -ne 'Interactive' -or $RunLevel -ne 'Limited') {throw 'principal'}; @{UserId=$UserId;LogonType=$LogonType;RunLevel=$RunLevel} }
function New-ScheduledTaskSettingsSet { param($ExecutionTimeLimit,[switch]$StartWhenAvailable,$MultipleInstances,[switch]$AllowStartIfOnBatteries,[switch]$DontStopIfGoingOnBatteries) if($MultipleInstances -ne 'IgnoreNew' -or !$StartWhenAvailable){throw 'settings'}; @{Enabled=$true;ExecutionTimeLimit='PT2H';StartWhenAvailable=$true;MultipleInstances=$MultipleInstances} }
function Register-ScheduledTask { param($TaskName,$TaskPath,$Description,$Action,$Trigger,$Settings,$Principal)
 $script:mock=[pscustomobject]@{TaskName=$TaskName;TaskPath=$TaskPath;Actions=@($Action);Triggers=@($Trigger);Description=$Description;State='Ready';Principal=$Principal;Settings=$Settings} }
function Set-ScheduledTask { param($TaskName,$TaskPath,$Trigger) $script:mock.Triggers=@($Trigger) }
function Enable-ScheduledTask { param($TaskName,$TaskPath) $script:mock.State='Ready' }
function Disable-ScheduledTask { param($TaskName,$TaskPath) $script:mock.State='Disabled' }
function Get-ScheduledTaskInfo { [pscustomobject]@{LastRunTime=(Get-Date);LastTaskResult=1;NextRunTime=(Get-Date).AddDays(1)} }
$body=[scriptblock]::Create((Get-Content -Raw "$PSScriptRoot/../ui/daily.ps1"))
$env:DR_ACTION='enable'
$state=& $body | ConvertFrom-Json
if(!$state.enabled -or $state.time -ne '17:42' -or !$state.next -or $state.code -ne 1){throw 'create'}
$env:DR_AT='08:55'
$state=& $body | ConvertFrom-Json
if($state.time -ne '08:55'){throw 'update'}
$env:DR_ACTION='disable'
$state=& $body | ConvertFrom-Json
if($state.enabled -or $state.next){throw 'disable'}
$script:mock.TaskName='DonationReceipts-synthetic-ProductDelta'
$script:mock.State='Ready'
$env:DR_ACTION='enable'
try{ & $body; throw 'conflict not rejected' }catch{ if($_.Exception.Message -notlike 'Conflict or missing*'){throw} }
Write-Output 'PASS mocked create, update, disable, conflict'
