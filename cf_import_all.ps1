# Imports the remaining LightCraft folders into Chromaforge (in place, sidecars read), one folder at a
# time, waiting before each one until Chromaforge has no task running. Log: Sorties\cf_import.log
# Safe to run again: photos already in the library are skipped as duplicates.
$cf  = 'C:\Program Files\Chromaforge\chromaforge-cli.exe'
$log = Join-Path $PSScriptRoot 'Sorties\cf_import.log'
# Headless: Chromaforge must be CLOSED, the CLI opens the library itself (no window to keep visible).
$lib = 'C:\Users\gdabo\Pictures\Chromaforge Library'
$link = @('--library', $lib)
if (Get-CimInstance Win32_Process -Filter "Name='chromaforge.exe'" | Where-Object { $_.CommandLine -notmatch '--cli' }) { Write-Host 'STOP: close Chromaforge first.'; exit 1 }
$folders = @(
  "S:\Photos\Lightroom\20's\2025", "S:\Photos\Lightroom\20's\2024", "S:\Photos\Lightroom\20's\2023",
  "S:\Photos\Lightroom\20's\2022", "S:\Photos\Lightroom\20's\2021", "S:\Photos\Lightroom\20's\2020",
  "S:\Photos\Lightroom\10's\2019", "S:\Photos\Lightroom\10's\2018", "S:\Photos\Lightroom\10's\2017",
  "S:\Photos\Lightroom\10's\2016", "S:\Photos\Lightroom\10's\2015", "S:\Photos\Lightroom\10's\2014",
  "S:\Photos\Lightroom\10's\2013", "S:\Photos\Lightroom\10's\2012", "S:\Photos\Lightroom\10's\2011",
  "S:\Photos\Lightroom\10's\2010",
  "S:\Photos\Lightroom\00's\2009", "S:\Photos\Lightroom\00's\2008", "S:\Photos\Lightroom\00's\2007",
  "S:\Photos\Lightroom\00's\2006", "S:\Photos\Lightroom\00's\2005", "S:\Photos\Lightroom\00's\2004",
  "S:\Photos\Lightroom\00's\2003",
  "S:\Photos\Lightroom\Ext", "S:\Photos\Lightroom\scan", "S:\Photos\Lightroom\20's\2026"
)
function Log($m) { $l = "{0:yyyy-MM-dd HH:mm:ss}  {1}" -f (Get-Date), $m; Write-Host $l; Add-Content -Path $log -Value $l -Encoding utf8 }
function WaitIdle {
  return   # headless: each import runs to its end before the next one starts
  while ($true) {
    $a = (& $cf run --connect activity.list 2>$null | Out-String) | ConvertFrom-Json
    # background preview building is not waited for: it runs almost all the time during an import
    $t = @($a.result.tasks | Where-Object { $_.kind -ne 'previews' })
    if ($t.Count -eq 0) { return }
    Write-Host ("  waiting: " + (($t | ForEach-Object { "$($_.label) $($_.done)/$($_.total)" }) -join ' ; '))
    Start-Sleep 15
  }
}
Log "=== start"
foreach ($f in $folders) {
  if (-not (Test-Path -LiteralPath $f)) { Log "MISSING $f"; continue }
  WaitIdle
  Log "import $f"
  $step = @{ command = 'library.import'; params = @{ paths = @($f); mode = 'add' } } | ConvertTo-Json -Compress -Depth 5
  $tmp = [IO.Path]::GetTempFileName()
  [IO.File]::WriteAllText($tmp, $step + "`n", (New-Object Text.UTF8Encoding $false))
  $out = & $cf run @link --script $tmp 2>&1 | Out-String
  Remove-Item $tmp
  try {
    $r = ($out.Trim().Split("`n") | Where-Object { $_.StartsWith('{') } | Select-Object -Last 1) | ConvertFrom-Json
    if ($r.ok) {
      $res = $r.result
      Log ("   ok: imported={0} duplicates={1} failed={2} {3}" -f (@($res.imported).Count, @($res.duplicates).Count, @($res.failed).Count, $(if ($res.taskId) { "task=$($res.taskId)" } else { "" })))
      if ($res.imported -is [int]) { Log "   imported (count) = $($res.imported)" }
    } else { Log "   REFUSED: $($r.error)" }
  } catch { Log ("   unreadable reply: " + $out.Substring(0, [Math]::Min(500, $out.Length))) }
}
WaitIdle
$i = (& $cf run @link catalog.info 2>$null | Out-String) | ConvertFrom-Json
Log "=== done: $($i.result.photos) photos in the library"
