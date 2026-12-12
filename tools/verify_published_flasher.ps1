param(
  [string]$ExpectedVersion,
  [string]$ExpectedCommit,
  [Parameter(Mandatory=$true)][string]$OutDir,
  [string]$Repository = "jimjury/FluxScope-Hub"
)
$ErrorActionPreference = 'Stop'
$probeDir = [IO.Path]::GetFullPath($OutDir)
New-Item -ItemType Directory -Path $probeDir -Force | Out-Null
$binDir = Join-Path $probeDir 'published-tool'
New-Item -ItemType Directory -Path $binDir -Force | Out-Null
gh release download hub-flasher-1.2.3 --repo $Repository --pattern FluxScope-ESP32-Flasher.exe --dir $binDir
if ($LASTEXITCODE -ne 0) { throw 'Published flasher download failed' }
$exe = Join-Path $binDir 'FluxScope-ESP32-Flasher.exe'
if ((Get-FileHash -LiteralPath $exe -Algorithm SHA256).Hash.ToLower() -ne '12448e63cd74959c6d180edadbc8be47f989e380661e8417ef2c07b5b9647715') { throw 'Published flasher changed' }
if (-not $ExpectedVersion) {
  $encoded = gh api "repos/$Repository/contents/firmware-release.txt?ref=esp32-ota-stable" --jq '.content'
  if ($LASTEXITCODE -ne 0) { throw 'Firmware index unavailable' }
  $tag = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String(($encoded -join ''))).Trim()
  if ($tag -notmatch '^hub-fw-(\d+\.\d+\.\d+)$') { throw 'Invalid firmware index' }
  $ExpectedVersion = $Matches[1]
}
if ($ExpectedVersion -notmatch '^\d+\.\d+\.\d+$') { throw 'Invalid expected version' }
$tag = 'hub-fw-' + $ExpectedVersion
$manifestDir = Join-Path $probeDir 'expected-manifest'
New-Item -ItemType Directory -Path $manifestDir -Force | Out-Null
gh release download $tag --repo $Repository --pattern firmware-usb-manifest.json --dir $manifestDir
if ($LASTEXITCODE -ne 0) { throw 'Published firmware metadata unavailable' }
$manifest = Get-Content -LiteralPath (Join-Path $manifestDir 'firmware-usb-manifest.json') -Raw | ConvertFrom-Json
if ($manifest.version -ne $ExpectedVersion -or $manifest.tag -ne $tag) { throw 'Published metadata version mismatch' }
if ($ExpectedCommit -and $manifest.commit -ne $ExpectedCommit) { throw 'Published metadata commit mismatch' }
$taskCache = Join-Path $probeDir 'isolated-localappdata'
New-Item -ItemType Directory -Path $taskCache -Force | Out-Null
$passed = $false
$failures = @()
for ($attempt = 1; $attempt -le 3; $attempt++) {
  $resultFile = Join-Path $probeDir ("online-$attempt.txt")
  $startInfo = [Diagnostics.ProcessStartInfo]::new($exe)
  $startInfo.UseShellExecute = $false
  $startInfo.CreateNoWindow = $true
  $startInfo.WindowStyle = [Diagnostics.ProcessWindowStyle]::Hidden
  $startInfo.ArgumentList.Add('--smoke-online')
  $startInfo.ArgumentList.Add($resultFile)
  $startInfo.Environment['LOCALAPPDATA'] = $taskCache
  $process = [Diagnostics.Process]::Start($startInfo)
  if (-not $process.WaitForExit(210000)) {
    $process.Kill()
    $failures += 'Online callbacks timed out'
  } elseif ($process.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $resultFile) -or -not ((Get-Content -LiteralPath $resultFile -Raw).StartsWith('PASS:'))) {
    $failures += ('Online callbacks failed: ' + $(if (Test-Path -LiteralPath $resultFile) { Get-Content -LiteralPath $resultFile -Raw } else { 'No result' }))
  } else {
    $downloaded = Join-Path $taskCache "FluxScope/updates/$tag/FluxScope-Hub-rndis.bin"
    if ((Test-Path -LiteralPath $downloaded) -and (Get-FileHash -LiteralPath $downloaded -Algorithm SHA256).Hash.ToLower() -eq $manifest.files.'FluxScope-Hub-rndis.bin'.sha256) {
      $passed = $true
      break
    }
    $failures += 'Updater has not received the current stable index yet'
  }
  if ($attempt -lt 3) { Start-Sleep -Seconds 10 }
}
if (-not $passed) { throw ($failures -join [Environment]::NewLine) }
@{
  status = 'PASS'
  component = 'esp32'
  version = $ExpectedVersion
  commit = $manifest.commit
  sha256 = $manifest.files.'FluxScope-Hub-rndis.bin'.sha256
  tool = 'published hub-flasher-1.2.3'
  scope = 'Actual Tk engine/check/download/manual-file/folder callbacks; no serial write'
} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $probeDir 'result.json') -Encoding utf8
Write-Output "PASS published flasher discovered and downloaded $tag with the exact release SHA256"
