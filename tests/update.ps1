# Usage: update.ps1 <GoDraw.exe> <its records.db> <installer> <options...>
#
# Run on a hidden desktop (hidden_desktop.py), with LOCALAPPDATA set to a folder
# of the tests whose settings let GoDraw read nothing that the user does: runs
# the installer with the options, and prints its exit code. Then it waits for
# the records of a GoDraw that the installer opened, prints how many GoDraw of
# that folder run, and stops them.
param($exe, $records, $installer)
$ErrorActionPreference = "Stop"
# Without a path, the search below would find other programs.
if (-not $exe -or -not (Test-Path $exe)) { throw "no GoDraw at '$exe'" }

$setup = Start-Process $installer -ArgumentList $args -PassThru
# Not for what it started, like -Wait would.
$setup.WaitForExit()
"installer " + $setup.ExitCode
$end = (Get-Date).AddSeconds(15)
while (-not (Test-Path $records) -and (Get-Date) -lt $end) {
    Start-Sleep -Milliseconds 200
}
$opened = @(Get-Process | Where-Object { $_.Path -and $_.Path -eq $exe })
"opened " + $opened.Count
# Only right because their data is not that of the user.
$opened | ForEach-Object { $_.Kill() }
