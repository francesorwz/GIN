[CmdletBinding()]
param([switch]$Offline, [string]$OutputDir)
$ErrorActionPreference='Stop'
$repo=(Resolve-Path "$PSScriptRoot/..").Path
if(!$OutputDir){$OutputDir=Join-Path $repo 'dist/GIN2'}
$dest=[IO.Path]::GetFullPath($OutputDir)
if(Test-Path -LiteralPath $dest){throw 'Destino existente. Escolha uma pasta nova.'}
$target=Join-Path $repo 'target/gin2'
$env:CARGO_TARGET_DIR=$target
$env:VODKA_BUILD_ID='gin2-077-6a4f304'
$env:CARGO_BUILD_JOBS='2'
$env:CARGO_INCREMENTAL='0'
$env:CARGO_PROFILE_RELEASE_LTO='fat'
$env:CARGO_PROFILE_RELEASE_CODEGEN_UNITS='1'
$env:CARGO_PROFILE_RELEASE_DEBUG='0'
$env:CFLAGS='/arch:AVX'
$env:CXXFLAGS='/arch:AVX'
$flags=@('-C','target-cpu=ivybridge','-C','target-feature=-avx2,-fma,-bmi1,-bmi2,-movbe,-lzcnt',"--remap-path-prefix=$env:USERPROFILE=/gin","--remap-path-prefix=$repo=/gin",'-C','link-arg=/PDBALTPATH:%_PDB%')
$env:CARGO_ENCODED_RUSTFLAGS=$flags -join [char]31
Push-Location $repo
try{
    $opts=@('build','--locked','--release','-p','larp','--bin','vodka')
    if($Offline){$opts+='--offline'}
    cargo +1.98.1-msvc @opts
    if($LASTEXITCODE){throw 'Motor'}
    $bin=Join-Path $dest 'bancada'
    New-Item -ItemType Directory -Path "$bin/scripts" | Out-Null
    rustc +1.98.1-msvc --edition 2021 -C target-cpu=ivybridge -C opt-level=2 --remap-path-prefix "$env:USERPROFILE=/gin" -C 'link-arg=/PDBALTPATH:%_PDB%' gin/Perfil.rs -o "$bin/Perfil.exe"
    if($LASTEXITCODE){throw 'Perfil'}
    & "$env:SystemRoot\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /win32icon:.\gin\GIN.ico /codepage:65001 /target:winexe /platform:x64 /optimize+ "/out:$dest\GIN Hub.exe" /r:System.Drawing.dll /r:System.Windows.Forms.dll .\gin\Hub.cs
    if($LASTEXITCODE){throw 'Hub'}
    Copy-Item -LiteralPath "$target/release/vodka.exe",'gin/Guia.html','gin/Medir.py','gin/Resumo.py' -Destination $bin
    Copy-Item -LiteralPath "$target/release/shader-replace" -Destination $bin -Recurse -Exclude '.vodka-build'
    Copy-Item -LiteralPath 'scripts/get-runtimes.ps1' -Destination "$bin/scripts"
    Copy-Item -LiteralPath 'gin/Instalar runtimes.cmd','LICENSE','README.md' -Destination $dest
    $selftest=Start-Process -FilePath "$dest\GIN Hub.exe" -WorkingDirectory $dest -ArgumentList '--self-test' -WindowStyle Hidden -Wait -PassThru
    if($selftest.ExitCode){throw 'Autoteste do Hub'}
    Write-Output "GIN 2 em $dest"
}finally{Pop-Location}
