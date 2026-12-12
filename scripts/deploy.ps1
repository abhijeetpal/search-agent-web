<#
 One-shot setup for Windows: venv + dependencies + Ollama model selection.
 Usage: .\scripts\deploy.ps1 [-Model NAME] [-Semantic] [-Dev] [-NoPull] [-Run]
#>
param([string]$Model = "", [switch]$Semantic, [switch]$Dev, [switch]$NoPull, [switch]$Run)
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

$py = if ($env:PYTHON) { $env:PYTHON } else { "python" }
if (-not (Get-Command $py -ErrorAction SilentlyContinue)) { throw "Python 3.10+ not found" }
& $py -c "import sys; sys.exit(sys.version_info < (3,10))"
if ($LASTEXITCODE -ne 0) { throw "Python 3.10+ required" }
if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) { throw "Ollama not found. Install from https://ollama.com" }

Write-Host "==> Creating virtual environment (.venv)"
if (-not (Test-Path .venv)) { & $py -m venv .venv }
$venvPy = ".\.venv\Scripts\python.exe"
& $venvPy -m pip install --upgrade pip | Out-Null

$extras = @()
if ($Semantic) { $extras += "semantic" }
if ($Dev) { $extras += "dev" }
$spec = if ($extras.Count) { ".[" + ($extras -join ",") + "]" } else { "." }
Write-Host "==> Installing dependencies"
& $venvPy -m pip install -e $spec
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }

function Test-Ollama { try { Invoke-RestMethod http://localhost:11434/api/tags -TimeoutSec 2 | Out-Null; $true } catch { $false } }
if (-not (Test-Ollama)) {
  Write-Host "==> Starting 'ollama serve' in the background"
  Start-Process ollama -ArgumentList "serve" -WindowStyle Hidden
  1..20 | ForEach-Object { if (-not (Test-Ollama)) { Start-Sleep 1 } }
}

$installed = @(ollama list | Select-Object -Skip 1 | ForEach-Object { ($_ -split "\s+")[0] } | Where-Object { $_ })
if (-not $Model) {
  Write-Host "==> Installed Ollama models:"
  for ($i = 0; $i -lt $installed.Count; $i++) { Write-Host ("  {0}) {1}" -f ($i + 1), $installed[$i]) }
  $ans = Read-Host "Pick a number, or type a model name to download [gemma4:e4b]"
  if (-not $ans) { $ans = "gemma4:e4b" }
  if ($ans -match '^\d+$' -and [int]$ans -ge 1 -and [int]$ans -le $installed.Count) { $Model = $installed[[int]$ans - 1] }
  else { $Model = $ans }
}
if (-not $NoPull -and ($installed -notcontains $Model)) {
  Write-Host "==> Pulling $Model"
  ollama pull $Model
}

Set-Content -Path .env -Value "RAG_LLM_MODEL_NAME=$Model" -Encoding ascii
Write-Host "==> Saved model choice to .env (RAG_LLM_MODEL_NAME=$Model)"
Write-Host "==> Done. Start with: .\scripts\run.ps1"
if ($Run) { & "$PSScriptRoot\run.ps1" }
