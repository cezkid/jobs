# The sign that a start runs: on screen from the double-click until the side tab is up.
# start-windows.bat runs it beside the start, in the program's folder. Closes when .data\start-done is as new
# as this process (app/launch.py START_DONE), after $CapS, or on a click. app/docs/app-window.md #The Desktop icon.
# WPF, not WinForms: ShowActivated = $false shows it w/o taking the keyboard, which VS Code must get.
# Windows PowerShell 5.1. ASCII only: 5.1 reads a file w/o BOM as ANSI. No compiled C#.
param([string]$Root = '.')

$CapS = 60
$PollMs = 100

# anything that fails = no sign; the start never depends on it
try {
    # down to the whole second: a done file of the same second counts, the last start's never does
    $since = (Get-Process -Id $PID).StartTime.ToUniversalTime()
    $since = $since.AddTicks(-($since.Ticks % [TimeSpan]::TicksPerSecond))
    $done = Join-Path (Resolve-Path -LiteralPath $Root).Path '.data\start-done'

    Add-Type -AssemblyName PresentationFramework

    $dark = $false
    try {
        $theme = Get-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize' -Name AppsUseLightTheme -ErrorAction Stop
        $dark = $theme.AppsUseLightTheme -eq 0
    } catch { }
    $paper, $ink, $rule = if ($dark) { '#1c1c1e', '#f2f2f2', '#48484a' } else { '#ffffff', '#000000', '#c8c8c8' }

    $window = [Windows.Markup.XamlReader]::Parse(@"
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation" Title="CEZ Job Finder"
        Width="300" Height="110" WindowStyle="None" ResizeMode="NoResize" ShowInTaskbar="False"
        ShowActivated="False" Topmost="True" WindowStartupLocation="CenterScreen" Background="$paper">
  <Border BorderBrush="$rule" BorderThickness="1">
    <StackPanel VerticalAlignment="Center">
      <TextBlock Text="Opening CEZ Job Finder..." FontFamily="Segoe UI" FontSize="15" Foreground="$ink" HorizontalAlignment="Center"/>
      <ProgressBar IsIndeterminate="True" Width="160" Height="6" Margin="0,18,0,0"/>
    </StackPanel>
  </Border>
</Window>
"@)
    $window.Add_MouseDown({ $window.Close() })
    # the Desktop shortcut starts the launcher minimized: the sign is never to follow it there
    $window.Add_Loaded({ $window.WindowState = [Windows.WindowState]::Normal })

    $began = Get-Date
    $timer = New-Object Windows.Threading.DispatcherTimer
    $timer.Interval = [TimeSpan]::FromMilliseconds($PollMs)
    $timer.Add_Tick({
        # an error left in a tick would repeat 10 times a second => close instead
        try {
            if (((Get-Date) - $began).TotalSeconds -ge $CapS) { $window.Close(); return }
            if ([System.IO.File]::Exists($done) -and [System.IO.File]::GetLastWriteTimeUtc($done) -ge $since) { $window.Close() }
        } catch { $window.Close() }
    })
    $timer.Start()
    [void]$window.ShowDialog()
    $timer.Stop()
} catch { }
