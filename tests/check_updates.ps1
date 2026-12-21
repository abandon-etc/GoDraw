# Usage: check_updates.ps1 <GoDraw.exe> <its records.db> <name of the page>
#        <card> <button> <what the card says then>
#
# Run on a hidden desktop (hidden_desktop.py), with LOCALAPPDATA set to a folder
# of the tests whose settings let GoDraw read nothing that the user does, and
# with the GitHub of the tests as its proxy: lets an installed GoDraw look for
# a newer release as the user would, by the names of what is clicked, and
# waits for what it says then.
param($exe, $records, $page, $card, $button, $expected)
$ErrorActionPreference = "Stop"
. "$PSScriptRoot\godraw_ui.ps1"

$godraw = Start-Process $exe -PassThru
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
    "says " + (Find-Item $expected "Text" $card).Current.Name
} finally {
    # Only right because its data is not that of the user.
    if (-not $godraw.HasExited) { $godraw.Kill() }
}
