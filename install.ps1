<#
  install.ps1 - installs the mcp-gateway NODE role on Windows: a computer you control through a hub.

  !!! WRITTEN BUT NOT TESTED ON A REAL WINDOWS MACHINE !!!
  It was written and reviewed on Linux; only the OS-independent parts are unit-tested (tests/unit_windows.py).
  Expect rough edges. If a step fails, the previous install is put back.

    .\install.ps1 -Hub <URL> -Code <CODE> [-Name NAME]   install (or upgrade) and join the hub
    .\install.ps1                                         install / upgrade only (join later: mcp-gateway join URL CODE)
    .\install.ps1 -Uninstall [-KeepData] [-Yes]

  What it never does: install a hub, set up Tailscale Funnel (public access), touch the Windows certificate
  store, or change other apps' settings. Services: two Scheduled Tasks that start when you log in
  (mcp-gateway, mcp-gateway-approver), each restarting its program forever.
  Needs: git, Python 3 (python.exe or py.exe), Tailscale (logged in with the same account as the hub).
#>
param(
  [string]$Hub = "",
  [string]$Code = "",
  [string]$Name = "",
  [switch]$NoBackends,
  [switch]$Uninstall,
  [switch]$KeepData,
  [switch]$Yes
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 3

$Repo = Split-Path -Parent $MyInvocation.MyCommand.Path
$HomeDir = if ($env:MCPGW_HOME) { $env:MCPGW_HOME } else { Join-Path $env:USERPROFILE '.mcp-gateway' }
$Upstream = if ($env:MCPGW_UPSTREAM) { $env:MCPGW_UPSTREAM } else { 'https://github.com/hoophq/mcpproxy' }
$UpstreamCommit = '5566d29d02165158a57164ff8c3c23dd895355cc'   # same as install.sh
$DcgVersion = 'v0.17.0'                                         # same as install.sh
$Total = 8
$script:Backup = ''
$script:NoTerminal = $false

function Find-Python {
  foreach ($c in @('python', 'py')) {
    $p = Get-Command $c -ErrorAction SilentlyContinue
    if ($p) { return $p.Source }
  }
  return $null
}
$Py = Find-Python
$Cli = Join-Path $HomeDir 'bin\mcp-gateway'

function Invoke-Cli { & $Py -I $Cli @args; if ($LASTEXITCODE -ne 0) { throw "mcp-gateway $($args -join ' ') failed" } }

# ------------------------------------------------------------------ uninstall
if ($Uninstall) {
  Write-Host "This will stop and delete the Scheduled Tasks mcp-gateway and mcp-gateway-approver,"
  Write-Host "turn off this gateway's tailnet paths (port 8766)$(if (-not $KeepData) { ", and DELETE $HomeDir" })."
  if (-not $Yes) {
    $a = Read-Host 'Continue? [y/N]'
    if ($a -notmatch '^(y|yes)$') { Write-Host 'Aborted.'; exit 0 }
  }
  foreach ($t in @('mcp-gateway-approver', 'mcp-gateway')) {
    schtasks /End /TN $t 2>$null | Out-Null
    schtasks /Delete /TN $t /F 2>$null | Out-Null
  }
  if (Get-Command tailscale -ErrorAction SilentlyContinue) {
    foreach ($p in @('/mcp', '/healthz', '/join', '/pair', '/device')) { tailscale serve --https=8766 --set-path=$p off 2>$null | Out-Null }
  }
  if (-not $KeepData -and (Test-Path (Join-Path $HomeDir 'settings.json'))) { Remove-Item -Recurse -Force $HomeDir }
  Write-Host 'Removed. On the hub, remove this device too: mcp-gateway devices forget NAME --yes'
  exit 0
}

# ------------------------------------------------------------------ helpers
New-Item -ItemType Directory -Force -Path (Join-Path $HomeDir 'logs') | Out-Null
$Log = Join-Path $HomeDir ("logs\install-" + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.log')
New-Item -ItemType File -Force -Path $Log | Out-Null
$Tmp = Join-Path $env:TEMP ('w11c-sandbox.' + [guid]::NewGuid().ToString('N').Substring(0, 6))
New-Item -ItemType Directory -Force -Path $Tmp | Out-Null

function Restore-Backup {
  if (-not $script:Backup -or -not (Test-Path $script:Backup)) { return }
  Get-ChildItem $script:Backup | ForEach-Object {
    $dest = if ($_.Name -eq 'mcpproxyd.exe') { Join-Path $HomeDir 'bin\mcpproxyd.exe' } else { Join-Path $HomeDir $_.Name }
    try { Copy-Item -Force $_.FullName "$dest.restore"; Move-Item -Force "$dest.restore" $dest } catch { Write-Host "could not restore $dest" }
  }
  schtasks /End /TN mcp-gateway 2>$null | Out-Null
  schtasks /Run /TN mcp-gateway 2>$null | Out-Null
}

$script:N = 0
function Step([string]$What, [string]$Fix, [scriptblock]$Body) {
  $script:N++
  Write-Host -NoNewline "[$($script:N)/$Total] $What ... "
  Add-Content -Path $Log -Value "==== [$($script:N)/$Total] $What"
  try {
    & $Body *>> $Log
    Write-Host 'ok'
  } catch {
    Write-Host 'FAILED'
    Add-Content -Path $Log -Value $_
    Restore-Backup
    Write-Host ''
    Write-Host "Install stopped: $What"
    if ($Fix) { Write-Host "Fix:  $Fix" }
    if ($script:Backup) { Write-Host "Your previous install was restored from $($script:Backup)." }
    Write-Host "Full log: $Log"
    Remove-Item -Recurse -Force $Tmp -ErrorAction SilentlyContinue
    exit 1
  }
}

function Test-Sha256([string]$File, [string]$Want) {
  $have = (Get-FileHash -Algorithm SHA256 -Path $File).Hash.ToLower()
  if ($have -ne $Want.ToLower()) { throw "checksum mismatch for $File" }
}

# ------------------------------------------------------------------ steps
Write-Host "mcp-gateway installer for a Windows DEVICE (node)   (log: $Log)"
Write-Host 'NOTE: written but NOT tested on a real Windows machine.'

Step 'Checking required tools' 'install git, Python 3 and Tailscale, then re-run' {
  foreach ($t in @('git', 'tailscale')) { if (-not (Get-Command $t -ErrorAction SilentlyContinue)) { throw "missing: $t" } }
  if (-not $Py) { throw 'missing: Python 3 (python.exe or py.exe)' }
  New-Item -ItemType Directory -Force -Path (Join-Path $HomeDir 'bin') | Out-Null
}

Step 'Backing up the current install (trust, OAuth clients, keys)' "check free disk space in $HomeDir" {
  $files = @('trusted.json', 'oauth-clients.json', 'oauth-signing-key.pem', 'oauth-refresh.json', 'settings.json', 'settings.json.bak', 'gateway.env', 'gateway.env.bak', 'config.yaml')
  $have = $files | Where-Object { Test-Path (Join-Path $HomeDir $_) }
  if (-not $have -and -not (Test-Path (Join-Path $HomeDir 'bin\mcpproxyd.exe'))) { 'fresh install: nothing to back up'; return }
  $script:Backup = Join-Path $HomeDir ('backups\pre-install-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
  New-Item -ItemType Directory -Force -Path $script:Backup | Out-Null
  foreach ($f in $have) { Copy-Item -Force (Join-Path $HomeDir $f) $script:Backup }
  if (Test-Path (Join-Path $HomeDir 'bin\mcpproxyd.exe')) { Copy-Item -Force (Join-Path $HomeDir 'bin\mcpproxyd.exe') $script:Backup }
  "backup: $($script:Backup)"
}

$script:Go = ''
Step 'Go toolchain' 'check your internet connection, then re-run .\install.ps1' {
  if ($env:MCPGW_GO) { $script:Go = $env:MCPGW_GO; & $script:Go version; return }
  $sys = Get-Command go -ErrorAction SilentlyContinue
  if ($sys) {
    $v = (& go env GOVERSION) -replace '^go', ''
    if ([version]($v -replace '[^0-9.].*$', '') -ge [version]'1.26.2') { $script:Go = $sys.Source; "using system go $v"; return }
  }
  $goExe = Join-Path $HomeDir 'go\bin\go.exe'
  if (-not (Test-Path $goExe)) {
    $rel = Invoke-RestMethod 'https://go.dev/dl/?mode=json'
    $f = $rel[0].files | Where-Object { $_.os -eq 'windows' -and $_.arch -eq 'amd64' -and $_.kind -eq 'archive' } | Select-Object -First 1
    if (-not $f) { throw 'no Go download for windows/amd64' }
    $zip = Join-Path $Tmp $f.filename
    Invoke-WebRequest -UseBasicParsing -Uri ('https://go.dev/dl/' + $f.filename) -OutFile $zip
    Test-Sha256 $zip $f.sha256
    Expand-Archive -Force -Path $zip -DestinationPath $HomeDir
  }
  $script:Go = $goExe
  & $script:Go version
}

Step 'Building the gateway (patched mcpproxy)' 're-run .\install.ps1 (the log shows the compiler error)' {
  $src = Join-Path $HomeDir 'src'
  if (-not (Test-Path (Join-Path $src '.git'))) { git clone $Upstream $src; if ($LASTEXITCODE) { throw 'git clone failed' } }
  git -C $src fetch -q origin 2>$null
  git -C $src checkout -q -f $UpstreamCommit; if ($LASTEXITCODE) { throw 'git checkout failed' }
  git -C $src clean -fdq
  git -C $src apply --whitespace=nowarn (Join-Path $Repo 'patches\mcpproxy.patch'); if ($LASTEXITCODE) { throw 'patch does not apply' }
  Push-Location $src
  try { & $script:Go build -o (Join-Path $HomeDir 'bin\mcpproxyd.new.exe') ./cmd/mcpproxyd; if ($LASTEXITCODE) { throw 'go build failed' } } finally { Pop-Location }
  & (Join-Path $HomeDir 'bin\mcpproxyd.new.exe') -version; if ($LASTEXITCODE) { throw 'new binary does not run' }
  Move-Item -Force (Join-Path $HomeDir 'bin\mcpproxyd.new.exe') (Join-Path $HomeDir 'bin\mcpproxyd.exe')
}

Step "Command guard (dcg $DcgVersion)" '' {
  $dst = Join-Path $HomeDir 'bin\dcg.exe'
  if (Test-Path $dst) { 'dcg present'; return }
  if ($env:MCPGW_DCG) { Copy-Item -Force $env:MCPGW_DCG $dst; return }
  $base = "https://github.com/Dicklesworthstone/destructive_command_guard/releases/download/$DcgVersion"
  $asset = 'dcg-x86_64-pc-windows-msvc.zip'
  try {
    Invoke-WebRequest -UseBasicParsing -Uri "$base/$asset" -OutFile (Join-Path $Tmp $asset)
    Invoke-WebRequest -UseBasicParsing -Uri "$base/$asset.sha256" -OutFile (Join-Path $Tmp "$asset.sha256")
    Test-Sha256 (Join-Path $Tmp $asset) ((Get-Content (Join-Path $Tmp "$asset.sha256") -Raw).Split(' ')[0].Trim())
    Expand-Archive -Force -Path (Join-Path $Tmp $asset) -DestinationPath (Join-Path $Tmp 'dcg')
    Copy-Item -Force (Get-ChildItem -Recurse (Join-Path $Tmp 'dcg') -Filter 'dcg.exe' | Select-Object -First 1).FullName $dst
  } catch {
    # Fail closed: without dcg the terminal tools are not added at all (the gateway would refuse every
    # terminal command anyway, because the guard fails closed when it cannot run).
    $script:NoTerminal = $true
    "dcg for Windows not available ($_): the terminal backend will NOT be added"
  }
}

Step 'Installing the CLI and the approval popup' 're-run .\install.ps1' {
  # The CLI's modules first, so bin\mcp-gateway never runs without them.
  New-Item -ItemType Directory -Force (Join-Path $HomeDir 'mcpgw_commands') | Out-Null
  Copy-Item -Force (Join-Path $Repo 'gateway\mcpgw_commands\*.py') (Join-Path $HomeDir 'mcpgw_commands')
  Copy-Item -Force (Join-Path $Repo 'bin\mcp-gateway') $Cli
  foreach ($f in @('approver.py', 'devwatch.py', 'devwatch_proxy.py')) {
    $p = Join-Path $Repo "gateway\$f"
    if (Test-Path $p) { Copy-Item -Force $p (Join-Path $HomeDir $f) }
  }
}

Step 'Configuring (name, backends, config)' 'mcp-gateway render   (shows the error)' {
  $settings = Join-Path $HomeDir 'settings.json'
  if (-not (Test-Path $settings)) {
    '{"name":"","public_url":"","role":"standalone","backends":{},"clients":[]}' | Set-Content -Encoding ascii $settings
  }
  if ($Name) { Invoke-Cli name $Name }
  $env:MCPGW_RESTART_CMD = 'rem'
  if (-not $NoBackends -and -not $script:NoTerminal -and (Get-Command open-terminal -ErrorAction SilentlyContinue)) {
    $s = Get-Content -Raw $settings | ConvertFrom-Json
    if (-not ($s.backends.PSObject.Properties.Name -contains 'terminal')) { Invoke-Cli backend add terminal }
  }
  Remove-Item Env:\MCPGW_RESTART_CMD
  Invoke-Cli render
  & (Join-Path $HomeDir 'bin\mcpproxyd.exe') -config (Join-Path $HomeDir 'config.yaml') -env-file (Join-Path $HomeDir 'gateway.env') -check
  if ($LASTEXITCODE) { throw 'config check failed' }
}

Step 'Starting the gateway (Scheduled Tasks at logon) and checking it answers' 'mcp-gateway doctor' {
  Invoke-Cli win-setup
  for ($i = 0; $i -lt 60; $i++) {
    try { if ((Invoke-WebRequest -UseBasicParsing -TimeoutSec 1 'http://127.0.0.1:8765/healthz').StatusCode -eq 200) { return } } catch { }
    Start-Sleep -Milliseconds 500
  }
  throw 'gateway did not answer on 127.0.0.1:8765 within 30 s'
}
$script:Backup = ''   # past this point nothing is rolled back
Remove-Item -Recurse -Force $Tmp -ErrorAction SilentlyContinue

$joined = $false
if ($Hub -and $Code) {
  Write-Host ''
  Write-Host 'Joining the hub:'
  & $Py -I $Cli join $Hub $Code
  $joined = ($LASTEXITCODE -eq 0)
}
Write-Host ''
Write-Host '=================================================================='
if ($joined) {
  Write-Host '  DONE: this Windows computer is a device of the hub.'
  Write-Host "  Next: nothing here. Use the HUB's connector in your apps (on the hub: mcp-gateway connect)."
} elseif ($Hub -and $Code) {
  Write-Host '  Installed, but joining the hub failed (reason above).'
  Write-Host '  Next: get a new code on the hub (mcp-gateway pair), then here: mcp-gateway join HUB_URL CODE'
} else {
  Write-Host '  Installed. Next: on the hub run  mcp-gateway pair  and then here:'
  Write-Host "      $Py -I $Cli join HUB_URL CODE"
}
if ($script:NoTerminal) { Write-Host '  Note: no terminal tools on this computer (no command guard for Windows was available).' }
Write-Host '  Reminder: written but NOT tested on a real Windows machine. Check with: mcp-gateway doctor'
Write-Host '=================================================================='
exit 0
