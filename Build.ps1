#Requires -Version 7.0
param([switch]$ReuseFrontend)
$ErrorActionPreference='Stop'
Push-Location -LiteralPath $PSScriptRoot
try{
 if(Test-Path -LiteralPath 'release/BandTogetherStudio/BandTogetherStudio-AI'){
    throw 'Move the installed BandTogetherStudio-AI folder out of the build output before rebuilding.'
 }
 $python=Join-Path $PSScriptRoot '.build/venv/Scripts/python.exe'
 if(!(Test-Path -LiteralPath $python)){
    python -m venv .build/venv
    if($LASTEXITCODE){throw 'venv failed'}
 }
 & $python -m pip install -r requirements.txt
 if($LASTEXITCODE){throw 'pip failed'}
 if(!$ReuseFrontend){
    if(Test-Path -LiteralPath '.build/package/bin/npm-cli.js'){
      node .build/package/bin/npm-cli.js ci --no-fund --no-audit
      if($LASTEXITCODE){throw 'npm ci failed'}
      node .build/package/bin/npm-cli.js run build
    }else{
      npm.cmd ci --no-fund --no-audit
      if($LASTEXITCODE){throw 'npm ci failed'}
      npm.cmd run build
    }
    if($LASTEXITCODE){throw 'frontend build failed'}
 }
 & $python -m PyInstaller --noconfirm --distpath release --workpath .build/freeze BandTogetherStudio.spec
 if($LASTEXITCODE){throw 'PyInstaller failed'}
 & $python tests/package_release.py
 if($LASTEXITCODE){throw 'release packaging failed'}
 & $python -m PyInstaller --noconfirm --distpath release --workpath .build/freeze-portable BandTogetherStudio.spec -- --portable
 if($LASTEXITCODE){throw 'Portable build failed'}
 & $python tests/portable.py
 if($LASTEXITCODE){throw 'Portable validation failed'}
}finally{ Pop-Location }
