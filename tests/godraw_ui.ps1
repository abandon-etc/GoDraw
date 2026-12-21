# What the scripts that use an installed GoDraw like the user share. They
# start it as $godraw, and find what is clicked by its name.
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
