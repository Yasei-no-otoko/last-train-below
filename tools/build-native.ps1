# Build the Windows player with the installed MSVC toolchain and Ninja.
[CmdletBinding()]
param(
    [ValidateSet('Release','RelWithDebInfo','Debug')][string]$Configuration = 'Release',
    [ValidateRange(1,128)][int]$Jobs = 8,
    [switch]$Offline,
    [switch]$Standalone,
    [switch]$OitTests,
    [ValidateSet('dx12','vulkan','')][string]$PreferredApi = '',
    [string]$PackageDirectory,
    [string]$ShaderDirectory
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
if ($PackageDirectory) {$Standalone = $true}
$folder = if ($Standalone) {'build\native-standalone'} else {'build\native'}
$build = Join-Path $root $folder
if (-not (Get-Command cl.exe -CommandType Application -ErrorAction SilentlyContinue) -or
    $env:VSCMD_ARG_TGT_ARCH -ne 'x64') {
    $vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
    $vs = & $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
    if (-not $vs) {throw 'Install Visual Studio or Build Tools with the x64 desktop C++ workload.'}
    Import-Module (Join-Path $vs 'Common7\Tools\Microsoft.VisualStudio.DevShell.dll')
    Enter-VsDevShell -VsInstallPath $vs -SkipAutomaticLocation -DevCmdArguments '-arch=x64 -host_arch=x64 -no_logo'
}
$disconnected = if ($Offline) {'ON'} else {'OFF'}
$staticRuntime = if ($Standalone) {'ON'} else {'OFF'}
$testTargets = if ($OitTests) {'ON'} else {'OFF'}
if (-not $ShaderDirectory) {$ShaderDirectory = Join-Path $root 'build\native\shaders'}
$shaderPath = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($ShaderDirectory)
$options = @(
    "-DTRAIN_SHADER_DIR:PATH=$shaderPath"
    "-DCMAKE_BUILD_TYPE=$Configuration"
    "-DFETCHCONTENT_FULLY_DISCONNECTED=$disconnected"
    "-DTRAIN_STANDALONE=$staticRuntime"
    "-DTRAIN_BUILD_TEST_OIT=$testTargets"
    "-DTRAIN_PREFERRED_API=$PreferredApi"
)
& cmake.exe -G Ninja -S $root -B $build @options
if ($LASTEXITCODE) { throw "Native configure failed ($LASTEXITCODE)." }
$targets = @('LastTrainBelow')
if ($OitTests) {$targets += 'TestTrainOit','OitDemo'}
& cmake.exe --build $build --parallel $Jobs --target @targets
if ($LASTEXITCODE) { throw "Native build failed ($LASTEXITCODE)." }
if ($PackageDirectory) {
    $package = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($PackageDirectory)
    & cmake.exe --install $build --prefix $package
    if ($LASTEXITCODE) { throw "Staging failed ($LASTEXITCODE). Compile the native shaders and prepare the assets before installing." }
    Write-Output (Join-Path $package 'LastTrainBelow.exe')
} else {
    Write-Output (Join-Path $build 'LastTrainBelow.exe')
}
