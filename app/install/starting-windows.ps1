# The sign that a start runs: on screen from the double-click until the side tab is up.
# start-windows.bat runs it beside the start, in the program's folder. Closes when .data\start-done is as new
# as this process (app/launch.py START_DONE), after $CapS, or on a click. app/docs/app-window.md #The Desktop icon.
# Windows PowerShell 5.1 + WinForms. ASCII only: 5.1 reads a file w/o BOM as ANSI. No compiled C#.
param([string]$Root = '.')

$CapS = 45
$PollMs = 100
$Width = 300
$Height = 110

# anything that fails = no sign; the start never depends on it
try {
    # down to the whole second: a done file of the same second counts, the last start's never does
    $since = (Get-Process -Id $PID).StartTime.ToUniversalTime()
    $since = $since.AddTicks(-($since.Ticks % [TimeSpan]::TicksPerSecond))
    $done = Join-Path (Resolve-Path -LiteralPath $Root).Path '.data\start-done'

    Add-Type -AssemblyName System.Windows.Forms
    Add-Type -AssemblyName System.Drawing
    # before any control exists: w/o it the Marquee bar never moves
    [System.Windows.Forms.Application]::EnableVisualStyles()

    $dark = $false
    try {
        $theme = Get-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize' -Name AppsUseLightTheme -ErrorAction Stop
        $dark = $theme.AppsUseLightTheme -eq 0
    } catch { }
    $paper, $ink, $rule = if ($dark) { '#1c1c1e', '#f2f2f2', '#48484a' } else { '#ffffff', '#000000', '#c8c8c8' }

    $form = New-Object System.Windows.Forms.Form
    $form.Text = 'CEZ Job Finder'
    $form.FormBorderStyle = [System.Windows.Forms.FormBorderStyle]::None
    $form.TopMost = $true  # a VS Code window that opens would cover it before the side tab shows
    $form.ShowInTaskbar = $false
    $form.BackColor = [System.Drawing.ColorTranslator]::FromHtml($paper)
    $form.ClientSize = New-Object System.Drawing.Size($Width, $Height)
    $form.StartPosition = [System.Windows.Forms.FormStartPosition]::CenterScreen

    $label = New-Object System.Windows.Forms.Label
    $label.Text = 'Opening CEZ Job Finder...'
    $label.Font = New-Object System.Drawing.Font('Segoe UI', 11)
    $label.ForeColor = [System.Drawing.ColorTranslator]::FromHtml($ink)
    $label.TextAlign = [System.Drawing.ContentAlignment]::MiddleCenter
    $label.SetBounds(1, 24, $Width - 2, 26)

    $bar = New-Object System.Windows.Forms.ProgressBar
    $bar.Style = [System.Windows.Forms.ProgressBarStyle]::Marquee
    $bar.SetBounds(70, 70, $Width - 140, 8)

    foreach ($part in $form, $label, $bar) { $part.Add_Click({ $form.Close() }) }
    $form.Controls.Add($label)
    $form.Controls.Add($bar)
    $edge = New-Object System.Drawing.Pen([System.Drawing.ColorTranslator]::FromHtml($rule))
    $form.Add_Paint({ param($from, $paint) $paint.Graphics.DrawRectangle($edge, 0, 0, $Width - 1, $Height - 1) })
    # the Desktop shortcut starts the launcher minimized: the sign is never to follow it there
    $form.Add_Shown({ $form.WindowState = [System.Windows.Forms.FormWindowState]::Normal })

    $began = Get-Date
    $timer = New-Object System.Windows.Forms.Timer
    $timer.Interval = $PollMs
    $timer.Add_Tick({
        # an error left in a tick would repeat 10 times a second => close instead
        try {
            if (((Get-Date) - $began).TotalSeconds -ge $CapS) { $form.Close(); return }
            if ([System.IO.File]::Exists($done) -and [System.IO.File]::GetLastWriteTimeUtc($done) -ge $since) { $form.Close() }
        } catch { $form.Close() }
    })
    $timer.Start()
    [System.Windows.Forms.Application]::Run($form)
    $timer.Stop()
} catch { }
