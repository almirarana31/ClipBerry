param(
    [Parameter(Mandatory=$true)][string]$Archive,
    [string]$Python = "python",
    [int]$Scale = 100
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes,System.Windows.Forms,System.Drawing
Add-Type -TypeDefinition 'using System; using System.Runtime.InteropServices;
public static class ClipBerrySmokeWin {
[DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hwnd);
[DllImport("user32.dll")] public static extern void keybd_event(byte key, byte scan, uint flags, UIntPtr extra);
[DllImport("user32.dll")] public static extern bool PostMessage(IntPtr hwnd, uint message, IntPtr first, IntPtr second);
}'
function Wait-Value([scriptblock]$Check, [string]$Description) {
    $end = (Get-Date).AddSeconds(10)
    do {
        $value = & $Check
        if ($value) { return $value }
        Start-Sleep -Milliseconds 120
    } until ((Get-Date) -gt $end)
    throw "Timed out: $Description"
}
function Element-For([string]$Name, [int]$PidValue, $Root) {
    $nameCondition = New-Object Windows.Automation.PropertyCondition(
        [Windows.Automation.AutomationElement]::NameProperty,$Name)
    $pidCondition = New-Object Windows.Automation.PropertyCondition(
        [Windows.Automation.AutomationElement]::ProcessIdProperty,$PidValue)
    $conditions = [Windows.Automation.Condition[]]@($nameCondition,$pidCondition)
    $both = New-Object Windows.Automation.AndCondition(,$conditions)
    $Root.FindFirst([Windows.Automation.TreeScope]::Descendants,$both)
}
function Invoke-Element($Element) {
    $Element.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
}
function Trial-Key([byte]$Key, [bool]$Up) {
    [ClipBerrySmokeWin]::keybd_event($Key, 0, $(if ($Up) { 2 } else { 0 }), [UIntPtr]::Zero)
}

$root = Join-Path (Resolve-Path "$PSScriptRoot\..").Path ".build\package-smoke-$([guid]::NewGuid())"
$bundle = Join-Path $root 'extracted'
$profile = Join-Path $root 'profile'
New-Item -ItemType Directory -Path $profile -Force | Out-Null
Expand-Archive -LiteralPath $Archive -DestinationPath $bundle
$env:LOCALAPPDATA = $profile
$env:QT_SCALE_FACTOR = ($Scale / 100.0).ToString([Globalization.CultureInfo]::InvariantCulture)
$env:PYTHONHOME = $null
$env:PYTHONPATH = $null
$env:QT_PLUGIN_PATH = $null
$env:QT_QPA_PLATFORM_PLUGIN_PATH = $null
$env:QT_QPA_PLATFORM = $null
$desktop = [Windows.Automation.AutomationElement]::RootElement
$database = Join-Path $profile "ClipBerry\clipboard.sqlite3"
$Python = (Get-Command $Python).Source
$process = $null
$second = $null
function Start-ClipBerry {
    Start-Process -FilePath (Join-Path $bundle 'ClipBerry.exe') -WorkingDirectory $bundle -PassThru
}
function Read-Count([string]$Value) {
    $output = & $Python -c "import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); print(c.execute('SELECT coalesce(sum(copy_count),0) FROM clips WHERE text=?',(sys.argv[2],)).fetchone()[0])" $database $Value
    if ($LASTEXITCODE) { return -1 }
    [int]$output
}
try {
    $before = 'ClipBerry before consent synthetic fixture'
    [Windows.Forms.Clipboard]::SetText($before)
    $process = Start-ClipBerry
    $library = Wait-Value { Element-For 'ClipBerry Library' $process.Id $desktop } 'library window'
    $enable = Wait-Value { Element-For "Enable capture$([char]0x2026)" $process.Id $library } 'consent button'
    Invoke-Element $enable
    $dialog = Wait-Value { Element-For 'Enable clipboard capture?' $process.Id $desktop } 'consent dialog'
    $answer = Wait-Value {
        $button = Element-For 'Yes' $process.Id $dialog
        if ($button) { $button } else { Element-For '&Yes' $process.Id $dialog }
    } 'consent confirmation'
    Invoke-Element $answer
    Start-Sleep -Milliseconds 350
    if ((Read-Count $before) -ne 0) { throw 'Pre-consent clipboard was captured.' }

    $fixture = "External synthetic clip $([char]0x96ea)"
    [Windows.Forms.Clipboard]::SetText($fixture)
    $null = Wait-Value { (Read-Count $fixture) -eq 1 } 'external clipboard capture'
    [Windows.Forms.Clipboard]::SetText('External synthetic separator')
    $null = Wait-Value { (Read-Count 'External synthetic separator') -eq 1 } 'second external capture'
    [Windows.Forms.Clipboard]::SetText($fixture)
    $null = Wait-Value { (Read-Count $fixture) -eq 2 } 'external duplicate increment'
    Write-Output 'PASS fresh-profile consent, external Unicode capture and deduplication'

    $process.Refresh()
    [void][ClipBerrySmokeWin]::SetForegroundWindow($process.MainWindowHandle)
    Trial-Key 0x11 $false
    Trial-Key 0x12 $false
    Trial-Key 0x56 $false
    Trial-Key 0x56 $true
    Trial-Key 0x12 $true
    Trial-Key 0x11 $true
    $picker = Wait-Value { Element-For 'ClipBerry Quick Picker' $process.Id $desktop } 'global picker hotkey'
    $bounds = $picker.Current.BoundingRectangle
    if ($bounds.Width -lt 250 -or $bounds.Height -lt 300) { throw "Unexpected picker size: $bounds" }
    $fits = [Windows.Forms.Screen]::AllScreens | Where-Object {
        $_.WorkingArea.Left -le $bounds.Left -and $_.WorkingArea.Top -le $bounds.Top -and
        $_.WorkingArea.Right -ge $bounds.Right -and $_.WorkingArea.Bottom -ge $bounds.Bottom
    }
    if (!$fits) { throw "Picker is outside monitor work areas: $bounds" }
    $null = Wait-Value { Element-For 'Search clipboard history' $process.Id $picker } 'picker search'
    Start-Sleep -Milliseconds 300
    Trial-Key 0x0D $false
    Trial-Key 0x0D $true
    $null = Wait-Value { (Read-Count $fixture) -eq 3 } 'picker Enter copy'
    Start-Sleep -Milliseconds 220
    if ((Read-Count $fixture) -ne 3) { throw 'ClipBerry recaptured its own clipboard write.' }
    Write-Output "PASS global Ctrl+Alt+V, picker Enter, own-write suppression and work-area placement at $Scale% Qt scaling"

    $second = Start-ClipBerry
    if (!$second.WaitForExit(5000) -or $second.ExitCode -ne 0 -or $process.HasExited) {
        throw 'Second launch did not hand control to the existing instance.'
    }
    Write-Output 'PASS second launch hands off to the existing process'

    for ($n=0; $n -lt 12; $n++) {
        [Windows.Forms.Clipboard]::SetText("Rapid external synthetic $n")
        Start-Sleep -Milliseconds 20
    }
    $null = Wait-Value { (Read-Count 'Rapid external synthetic 11') -eq 1 } 'latest rapid clipboard update'
    $image = New-Object Drawing.Bitmap(1600,900)
    try {
        $image.SetPixel(20,20,[Drawing.Color]::Purple)
        [Windows.Forms.Clipboard]::SetImage($image)
        $null = Wait-Value {
            $count = & $Python -c "import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); print(c.execute('SELECT count(*) FROM clips WHERE image_blob IS NOT NULL').fetchone()[0])" $database
            $count -eq '1'
        } 'external bitmap capture'
    } finally {
        $image.Dispose()
    }
    Write-Output 'PASS rapid external updates and 1600x900 external bitmap capture'

    $settings = Wait-Value { Element-For 'Settings' $process.Id $library } 'settings button'
    Invoke-Element $settings
    $settingsWindow = Wait-Value { Element-For 'ClipBerry Settings' $process.Id $desktop } 'settings window'
    $private = Wait-Value { Element-For "Private mode$([char]0x2026)" $process.Id $settingsWindow } 'private mode button'
    Invoke-Element $private
    Start-Sleep -Milliseconds 350
    [Windows.Forms.Clipboard]::SetText('Private synthetic fixture')
    Start-Sleep -Milliseconds 350
    if ((Read-Count 'Private synthetic fixture') -ne 0) { throw 'Private-mode clipboard was captured.' }
    [void][ClipBerrySmokeWin]::PostMessage([IntPtr]$settingsWindow.Current.NativeWindowHandle, 0x10, [IntPtr]::Zero, [IntPtr]::Zero)
    [void][ClipBerrySmokeWin]::PostMessage([IntPtr]$library.Current.NativeWindowHandle, 0x10, [IntPtr]::Zero, [IntPtr]::Zero)
    Start-Sleep -Milliseconds 350
    if ($process.HasExited) { throw 'Closing the library terminated the tray process.' }
    Write-Output 'PASS private mode skips external clipboard; closing the library keeps the tray process running'

    Stop-Process -Id $process.Id
    $process.WaitForExit()
    $process = Start-ClipBerry
    $null = Wait-Value { Element-For 'ClipBerry Library' $process.Id $desktop } 'restarted library'
    [Windows.Forms.Clipboard]::SetText('Private after restart synthetic fixture')
    Start-Sleep -Milliseconds 500
    if ((Read-Count $fixture) -ne 3 -or (Read-Count 'Private after restart synthetic fixture') -ne 0) {
        throw 'History or private mode was lost after restart.'
    }
    Write-Output 'PASS persisted history and private mode after restart'
} finally {
    if ($null -ne $second -and !$second.HasExited) { Stop-Process -Id $second.Id }
    if ($null -ne $process -and !$process.HasExited) { Stop-Process -Id $process.Id }
}
