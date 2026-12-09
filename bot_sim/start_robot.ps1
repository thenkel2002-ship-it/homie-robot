# Starts the robot sim: Ollama (if not running), the brain server, then opens the page.
$env:OLLAMA_MODELS = "D:\Ollama\models"
$env:OLLAMA_NUM_PARALLEL = "2"        # two conversation slots: chat and the memory job don't erase each other
$env:OLLAMA_MAX_LOADED_MODELS = "2"   # main model + small helper both stay loaded
$up = $false
try { Invoke-RestMethod http://127.0.0.1:11434/api/version -TimeoutSec 2 | Out-Null; $up = $true } catch {}
if (-not $up) {
    Start-Process -WindowStyle Minimized "D:\Ollama\app\ollama.exe" -ArgumentList "serve"
    Start-Sleep 4
}
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
Start-Process "C:\Program Files\Python313\python.exe" -ArgumentList "-u", "`"$here\brain.py`""
Start-Sleep 6
Start-Process "http://localhost:8095"
