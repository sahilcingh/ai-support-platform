# Windows equivalent of the Makefile. Usage: .\tasks.ps1 <target>
# Example: .\tasks.ps1 ask "Which consumer groups are lagging?"
param(
    [Parameter(Mandatory = $true)][string]$Task,
    [Parameter(ValueFromRemainingArguments = $true)][string[]]$Rest
)

# Run from the project folder no matter where the terminal is, because the .venv path
# and the .env file are both relative to it.
Push-Location $PSScriptRoot
$py = ".\.venv\Scripts\python.exe"

try {
switch ($Task) {
    "venv"     { py -3.12 -m venv .venv; & $py -m pip install -r requirements.txt }
    "up"       { docker compose up -d --wait }
    "down"     { docker compose down }
    "seed"     { & $py -m scripts.seed_topics }
    "simulate" { & $py -m simulator.run_all }
    "lag"      { & $py -m scripts.watch_lag }
    "index"    { & $py -m app.rag }
    "ask"      { & $py -m app.graph ($Rest -join " ") }
    "run"      { & $py -m scripts.run_app }
    "eval"     { & $py -m eval.run_eval @Rest }
    "test"     { & $py -m pytest -q }
    default    { Write-Host "Unknown task '$Task'. Use: venv, up, down, seed, simulate, lag, index, ask, run, eval, test" }
}
}
finally {
    Pop-Location  # put the terminal back where it was, even after Ctrl+C
}
