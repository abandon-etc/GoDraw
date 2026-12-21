# Usage: uninstall_itself.ps1 <GoDraw.exe> <its records.db> <keep or discard>
#        <name of the page> <card> <button> <choice>
#
# Run on a hidden desktop (hidden_desktop.py), with LOCALAPPDATA set to a folder
# of the tests whose settings let GoDraw read nothing that the user does:
# uninstalls an installed GoDraw as the user would, by the names of what is
# clicked, and closes the last message of the uninstaller.
param($exe, $records, $answer, $page, $card, $button, $choice)
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
Add-Type @"
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;
public class Windows {
    delegate bool Each(IntPtr window, IntPtr data);
    [DllImport("user32.dll")]
    static extern bool EnumDesktopWindows(IntPtr desktop, Each each, IntPtr data);
    [DllImport("user32.dll")]
    static extern bool IsWindowVisible(IntPtr window);
    [DllImport("user32.dll")]
    static extern uint GetWindowThreadProcessId(IntPtr window, out uint process);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    static extern int GetClassName(IntPtr window, StringBuilder name, int size);
    [DllImport("user32.dll")]
    public static extern bool PostMessage(IntPtr window, uint message, IntPtr w, IntPtr l);
    // Those of a process, or the boxes of Windows of any.
    public static List<IntPtr> Of(uint process) {
        var found = new List<IntPtr>();
        EnumDesktopWindows(IntPtr.Zero, (window, data) => {
            uint owner;
            GetWindowThreadProcessId(window, out owner);
            var name = new StringBuilder(100);
            GetClassName(window, name, 100);
            bool box = name.ToString() == "#32770";
            if (IsWindowVisible(window) && (process == 0 ? box : owner == process))
                found.Add(window);
            return true;
        }, IntPtr.Zero);
        return found;
    }
}
"@
$element = [System.Windows.Automation.AutomationElement]
$invoke = [System.Windows.Automation.InvokePattern]::Pattern
$toggle = [System.Windows.Automation.TogglePattern]::Pattern

function Read-Items($window) {
    $element::FromHandle($window).FindAll(
        [System.Windows.Automation.TreeScope]::Descendants,
        [System.Windows.Automation.Condition]::TrueCondition
    )
}

# Returns what has the name in the window that something else is in, too.
function Find-Item($name, $type, $beside) {
    $end = (Get-Date).AddSeconds(8)
    while ((Get-Date) -lt $end) {
        foreach ($window in [Windows]::Of($godraw.Id)) {
            $items = @(Read-Items $window)
            if (-not ($items | Where-Object { $_.Current.Name -eq $beside })) { continue }
            foreach ($item in $items) {
                $is = $item.Current.ControlType.ProgrammaticName
                if ($item.Current.Name -eq $name -and $is -eq "ControlType.$type") {
                    return $item
                }
            }
        }
        Start-Sleep -Milliseconds 200
    }
    throw "no $type $name"
}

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
