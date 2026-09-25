@echo off
setlocal
cd /d "%~dp0"

if "%~1"=="" (
  set "HMM2_UNREAL_DIR=%USERPROFILE%\Desktop\unreal_x64"
) else (
  set "HMM2_UNREAL_DIR=%~1"
)

if not exist "%HMM2_UNREAL_DIR%\Unreal.exe" (
  echo ERROR: Unreal.exe not found: "%HMM2_UNREAL_DIR%"
  exit /b 1
)

python -u Source\Tools\sync_unreal_build.py --unreal-dir "%HMM2_UNREAL_DIR%" --guard-closed
if errorlevel 1 exit /b 1

echo === build current HMM2 ===
call build.cmd
if errorlevel 1 exit /b 1

echo === synchronize SPG + all PAKs with local Unreal ===
python -u Source\Tools\sync_unreal_build.py --unreal-dir "%HMM2_UNREAL_DIR%"
if errorlevel 1 (
  echo DEPLOY FAILED. If Unreal is already visible, close it and run this command again.
  exit /b 1
)

echo === launch exactly one visible Unreal; this console waits for it ===
pushd "%HMM2_UNREAL_DIR%"
"%HMM2_UNREAL_DIR%\Unreal.exe" hmm2_vdac2.spg
set "HMM2_UNREAL_RC=%ERRORLEVEL%"
popd
exit /b %HMM2_UNREAL_RC%
