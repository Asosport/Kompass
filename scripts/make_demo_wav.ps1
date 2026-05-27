# Generate demo_speech.wav for the Whisper pipeline self-test (Windows SAPI).
$outDir = Join-Path $PSScriptRoot "..\backend\data\sample_audio"
$path = Join-Path $outDir "demo_speech.wav"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null
Add-Type -AssemblyName System.Speech
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$synth.SetOutputToWaveFile($path)
$synth.Speak("Hello, this is a Kompass live transcription test. We need a dashboard by June with clear KPIs.")
$synth.Dispose()
Write-Host "Wrote $path ($((Get-Item $path).Length) bytes)"
