# Usage: update_itself.ps1 <GoDraw.exe> <its records.db> <name of the page>
#        <card> <button that checks> <button that updates> <question>
#
# Run on a hidden desktop (hidden_desktop.py), with LOCALAPPDATA and TEMP set to
# folders of the tests, settings that let GoDraw read nothing that the user
# does, and the GitHub of the tests as its proxy: lets an installed GoDraw
# update itself as the user would, by the names of what is clicked, and prints
# its exit code once it has ended. The installer that it ran goes on then.
param($exe, $records, $page, $card, $check, $update, $question)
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
    (Find-Item $check "Button" $card).GetCurrentPattern($invoke).Invoke()
    (Find-Item $update "Button" $card).GetCurrentPattern($invoke).Invoke()
    (Find-Item $update "Button" $question).GetCurrentPattern($invoke).Invoke()
    if (-not $godraw.WaitForExit(20000)) { throw "GoDraw still runs" }
    "godraw $($godraw.ExitCode)"
} finally {
    # Only right because its data is not that of the user.
    if (-not $godraw.HasExited) { $godraw.Kill() }
}
