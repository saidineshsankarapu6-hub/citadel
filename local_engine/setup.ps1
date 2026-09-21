# One-time setup of the on-premise engines (needs internet once; runs offline afterwards).
$ollama = (Get-Command ollama -ErrorAction SilentlyContinue).Source
if (-not $ollama) { $ollama = "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe" }
& $ollama pull qwen2.5:3b
& $ollama pull qwen2.5:1.5b
& $ollama pull qwen2.5vl:3b
& $ollama create citadel-reasoner -f "$PSScriptRoot\citadel-reasoner.Modelfile"
& $ollama create citadel-reasoner-lite -f "$PSScriptRoot\citadel-reasoner-lite.Modelfile"
& $ollama create citadel-vision -f "$PSScriptRoot\citadel-vision.Modelfile"
& $ollama list
