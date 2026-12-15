# Windows PowerShell 5.1 x64 and licensed EPLAN 2023 offline API + Pro Panel.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string] $PlatformBin,
    [Parameter(Mandatory)][string] $ProductBin,
    [Parameter(Mandatory)][string] $Project,
    [Parameter(Mandatory)][string] $Step,
    [Parameter(Mandatory)][string] $OutputEma
)
$ErrorActionPreference = 'Stop'
if (-not [Environment]::Is64BitProcess) { throw 'Use x64 Windows PowerShell.' }
$Project = (Resolve-Path -LiteralPath $Project).Path
$Step = (Resolve-Path -LiteralPath $Step).Path
$ProductBin = (Resolve-Path -LiteralPath $ProductBin).Path
$OutputEma = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputEma)
$receipt = "$OutputEma.json"
if ([IO.Path]::GetExtension($Step) -notin '.stp','.step' -or [IO.Path]::GetExtension($OutputEma) -ne '.ema') { throw 'Expected a STEP input and .ema output.' }
if ((Test-Path -LiteralPath $OutputEma) -or (Test-Path -LiteralPath $receipt)) { throw 'Choose a new output path.' }
if (-not (Test-Path -LiteralPath (Split-Path -Parent $OutputEma) -PathType Container)) { throw 'Output directory does not exist.' }
$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$work = New-Item -ItemType Directory -Path (Join-Path ([IO.Path]::GetTempPath()) ([Guid]::NewGuid().ToString('N')))
try {
    $exe = Join-Path $work.FullName 'ConvertStep.exe'
    $refs = foreach ($name in 'Starteru','Systemu','Baseu','DataModelu','HEServicesu','AFu') {
        $dll = (Resolve-Path -LiteralPath (Join-Path $PlatformBin "Eplan.EplApi.$name.dll")).Path
        if ($name -eq 'Starteru') { Copy-Item -LiteralPath $dll -Destination $work.FullName }
        "/reference:$dll"
    }
    & $csc /nologo /target:exe /platform:x64 "/out:$exe" @refs (Join-Path $PSScriptRoot 'ConvertStep.cs')
    if ($LASTEXITCODE -ne 0) { throw 'Compile failed against the supplied EPLAN binaries.' }
    $hash = (Get-FileHash -LiteralPath $Step -Algorithm SHA256).Hash
    & $exe $ProductBin $Project $Step $OutputEma
    if ($LASTEXITCODE -ne 0) { throw 'EPLAN conversion failed; see diagnostic output.' }
    if ($hash -ne (Get-FileHash -LiteralPath $Step -Algorithm SHA256).Hash) { throw 'STEP changed during conversion.' }
    [ordered]@{
        stepSHA256=$hash; emaSHA256=(Get-FileHash -LiteralPath $OutputEma -Algorithm SHA256).Hash
        method='Masterdata.GenerateMacrosFrom3DData'; step=[IO.Path]::GetFileName($Step)
        platformFileVersion=(Get-Item -LiteralPath (Join-Path $PlatformBin 'Eplan.EplApi.Systemu.dll')).VersionInfo.FileVersion
    } | ConvertTo-Json | Out-File -LiteralPath $receipt -Encoding utf8 -NoClobber
    Get-Item -LiteralPath $OutputEma,$receipt
} finally { Remove-Item -LiteralPath $work.FullName -Recurse -Force }
