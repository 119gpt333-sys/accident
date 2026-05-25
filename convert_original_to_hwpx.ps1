$ErrorActionPreference = 'Stop'
$src = Get-ChildItem -LiteralPath 'C:\Users\USER\Downloads' -Filter '81*.hwp' | Sort-Object LastWriteTime -Descending | Select-Object -First 1 -ExpandProperty FullName
if(-not $src){ throw 'source hwp not found' }
$outDir = 'C:\coding\accident-report-html\templates'
$out = Join-Path $outDir 'source_accident_original.hwpx'
New-Item -ItemType Directory -Force -Path $outDir | Out-Null
Write-Host "SRC=$src"
$hwp = New-Object -ComObject HWPFrame.HwpObject
try {
  try { $hwp.RegisterModule('FilePathCheckDLL', 'FilePathCheckerModule') | Out-Null } catch {}
  $opened = $hwp.Open($src, '', '')
  if (-not $opened) { throw "HWP Open failed" }
  $saved = $false
  foreach($fmt in @('HWPX','HWPML2X','HWPML2X_5','HWPX2','HWPML2X30')) {
    try {
      Write-Host "Trying format=$fmt"
      if(Test-Path $out){ Remove-Item $out -Force }
      $r = $hwp.SaveAs($out, $fmt, '')
      Start-Sleep -Milliseconds 500
      if(Test-Path $out) { $saved = $true; Write-Host "FORMAT_OK=$fmt"; break }
    } catch { Write-Host "Failed format=$fmt : $($_.Exception.Message)" }
  }
  if(-not $saved) { throw "SaveAs HWPX failed" }
  Write-Host "SAVED=$out"
} finally {
  try { $hwp.Quit() | Out-Null } catch {}
}
