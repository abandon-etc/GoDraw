# Usage: uninstall_itself.ps1 <GoDraw.exe> <its records.db> <keep or discard>
#        <name of the page> <card> <button> <choice>
#
# Run on a hidden desktop (hidden_desktop.py), with LOCALAPPDATA set to a folder
# of the tests whose settings let GoDraw read nothing that the user does:
# uninstalls an installed GoDraw as the user would, by the names of what is
# clicked, and closes the last message of the uninstaller.
param($exe, $records, $answer, $page, $card, $button, $choice)
$ErrorActionPreference = "Stop"
. "$PSScriptRoot\godraw_ui.ps1"

$godraw = Start-Process $exe -PassThru
# Or its exit code is not known later.
$null = $godraw.Handle
try {
    $end = (Get-Date).AddSeconds(10)
    while (-not (Test-Path $records) -and (Get-Date) -lt $end) {
        Start-Sleep -Milliseconds 200
    }
    Start-Sleep 1
    # Opens the main window of the first.
    Start-Process $exe -Wait
    (Find-Item $page "Button" $page).GetCurrentPattern($invoke).Invoke()
    (Find-Item $button "Button" $card).GetCurrentPattern($invoke).Invoke()
    $check = Find-Item $choice "CheckBox" $choice
    if ($answer -eq "discard") { $check.GetCurrentPattern($toggle).Toggle() }
    (Find-Item $button "Button" $choice).GetCurrentPattern($invoke).Invoke()
    if (-not $godraw.WaitForExit(10000)) { throw "GoDraw still runs" }
    "godraw $($godraw.ExitCode)"
} finally {
    # Only right because its data is not that of the user.
    if (-not $godraw.HasExited) { $godraw.Kill() }
}
$end = (Get-Date).AddSeconds(15)
while ((Get-Date) -lt $end) {
    foreach ($window in [Windows]::Of(0)) {
        "box " + ((Read-Items $window | ForEach-Object { $_.Current.Name }) -join "|")
        # A click on its only button, OK.
        $null = [Windows]::PostMessage($window, 0x111, [IntPtr]2, [IntPtr]0)
        # Until the uninstaller has ended, which ends with this desktop.
        Start-Sleep 1
        exit 0
    }
    Start-Sleep -Milliseconds 200
}
throw "the uninstaller said nothing"
