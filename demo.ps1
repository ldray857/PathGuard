param([ValidateSet("demo","test","bench","api","e2e")][string]$Mode = "demo")
$ErrorActionPreference = "Stop"
$python = $env:PATHGUARD_PYTHON
if (!$python) {
    $python = "D:\Anaconda\envs\pathguard\python.exe"
    if ($env:CONDA_DEFAULT_ENV -eq "pathguard" -or !(Test-Path -LiteralPath $python)) {
        $python = (Get-Command python.exe).Source
    }
}
& $python -X utf8 -u "$PSScriptRoot\db\windows_demo.py" $Mode
exit $LASTEXITCODE
