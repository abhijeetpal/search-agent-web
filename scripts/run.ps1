<# Start the web UI. Usage: .\scripts\run.ps1 [-Model NAME] [-Port N] [-BindHost H] #>
param([string]$Model = "", [int]$Port = 0, [string]$BindHost = "")
Set-Location (Join-Path $PSScriptRoot "..")
if (Test-Path .env) {
  Get-Content .env | Where-Object { $_ -match '^\s*[^#=]+=' } | ForEach-Object {
    $k, $v = $_ -split '=', 2; Set-Item "env:$($k.Trim())" $v.Trim()
  }
}
if ($Model) { $env:RAG_LLM_MODEL_NAME = $Model }
$a = @("-m", "src", "--server")
if ($Port) { $a += @("--port", $Port) }
if ($BindHost) { $a += @("--host", $BindHost) }
& .\.venv\Scripts\python.exe @a
