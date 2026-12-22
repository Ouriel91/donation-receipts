# In-memory ScheduledTasks substitutes. Never import or call the OS task cmdlets.
$ErrorActionPreference='Stop'
$env:DR_APP=$PSScriptRoot
$env:DR_PYTHON=(Get-Command powershell.exe).Source
$env:DR_NAME='DonationReceipts-UI-synthetic'
$env:DR_BIND='example'
$env:DR_AT='17:42'
$script:mock=$null
function Get-ScheduledTask { param($TaskName,$TaskPath) if ($script:mock) { $script:mock } }
function New-ScheduledTaskTrigger { param([switch]$Daily,$At,[switch]$Once,$RepetitionInterval,$RepetitionDuration,[switch]$AtLogOn,$User)
 if($AtLogOn){return @{CimClass=@{CimClassName='MSFT_TaskLogonTrigger'};UserId=$User;Enabled=$true}}
 if($Once){return @{Repetition=@{Interval=[xml.xmlconvert]::ToString($RepetitionInterval);Duration=[xml.xmlconvert]::ToString($RepetitionDuration)}}}
 @{StartBoundary=$At;DaysInterval=1;Enabled=$true;Repetition=$null} }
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
if($script:mock.Triggers.Count -ne 2 -or !$state.enabled -or $state.time -ne '17:42' -or !$state.next -or $state.code -ne 1){throw 'create'}
$script:mock.State='Running'
try{ & $body; throw 'busy not rejected' }catch{ if($_.Exception.Message -ne 'Busy'){throw} }
$script:mock.State='Ready'
$script:mock.Triggers[1].UserId='unrelated'
$env:DR_ACTION='status'
try{ & $body; throw 'mismatch not rejected' }catch{ if($_.Exception.Message -notlike 'Unexpected recovery*'){throw} }
$script:mock.Triggers=@($script:mock.Triggers[0])
$script:mock.Triggers[0].Repetition=$null
$state=& $body | ConvertFrom-Json
if(!$state.legacy -or $script:mock.Triggers.Count -ne 1){throw 'legacy status'}
$env:DR_ACTION='enable'
$env:DR_AT='08:55'
$state=& $body | ConvertFrom-Json
if($state.legacy -or $script:mock.Triggers.Count -ne 2 -or $state.time -ne '08:55'){throw 'update'}
$script:mock.Triggers=@($script:mock.Triggers[0],$script:mock.Triggers[0])
$env:DR_ACTION='disable'
$state=& $body | ConvertFrom-Json
if($state.enabled -or $state.next){throw 'disable'}
$script:mock.TaskName='DonationReceipts-synthetic-ProductDelta'
$script:mock.State='Ready'
$env:DR_ACTION='enable'
try{ & $body; throw 'conflict not rejected' }catch{ if($_.Exception.Message -notlike 'Conflict or missing*'){throw} }
Write-Output 'PASS mocked create, busy, mismatch, legacy upgrade, disable, conflict'
