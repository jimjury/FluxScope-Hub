# Run after extracting the SOURCE package. Creates a NEW private repo only, never touches FluxScope.
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (-not (Get-Command gh -ErrorAction SilentlyContinue) -or -not (Get-Command git -ErrorAction SilentlyContinue)) { throw 'Install Git and GitHub CLI first, then gh auth login.' }
if (Test-Path .git) { throw 'This launcher expects a fresh extracted source package without .git.' }
& gh auth status
if ($LASTEXITCODE -ne 0) { throw 'Please run gh auth login first.' }
$owner = (& gh api user --jq .login).Trim()
$target = "$owner/FluxScope-Hub"
& gh repo view $target *> $null
if ($LASTEXITCODE -eq 0) { throw 'Target repository already exists. This script refuses to overwrite it.' }
if (Test-Path runtime/library) { throw 'Remove private runtime/library from this publishing copy; keep it in your private working copy.' }
if (Test-Path cloud/store) { throw 'Remove private cloud/store from this publishing copy.' }
& git init -b main
if ($LASTEXITCODE -ne 0) { throw 'git init failed' }
& git add --all
if ($LASTEXITCODE -ne 0) { throw 'git add failed' }
$unsafe = & git diff --cached --name-only | Where-Object {$_ -match '(^|/)(library|runs|Archive|store)/|\.(pt|pth|ckpt|zip|dmp)$|(^|/)\.env$'}
if ($unsafe) { throw 'Private assets detected in staged files; aborting publication.' }
& git commit -m 'Initial FluxScope Hub integration source'
if ($LASTEXITCODE -ne 0) { throw 'git commit failed; configure Git identity first' }
& gh repo create $target --private --source=. --remote=origin --push
if ($LASTEXITCODE -ne 0) { throw 'Repository creation/push failed; inspect GitHub CLI output.' }
Write-Host "Repository: https://github.com/$target"
Write-Host 'Check GitHub Actions for firmware build artifacts. No claim of hardware validation.'
