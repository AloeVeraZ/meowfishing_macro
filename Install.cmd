@echo off
setlocal EnableExtensions DisableDelayedExpansion
rem Run from a complete extracted copy. Users need neither Python nor administrator access.
set "src=%~dp0"
if not exist "%src%setup_windows.py" goto :incomplete
if not exist "%src%update_check.py" goto :incomplete
if not exist "%src%shorelines.npz" goto :incomplete
set "arch=%PROCESSOR_ARCHITECTURE%"
if defined PROCESSOR_ARCHITEW6432 set "arch=%PROCESSOR_ARCHITEW6432%"
rem An emulated x64 process on ARM may report AMD64. Check the native system environment too.
for /f "tokens=3" %%A in ('reg.exe query "HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Environment" /v PROCESSOR_ARCHITECTURE 2^>nul ^| findstr /i "REG_SZ"') do set "arch=%%A"
if /i "%arch%"=="AMD64" goto :amd64
if /i "%arch%"=="ARM64" goto :arm64
echo Roblox needs 64-bit Windows. Detected %arch%. Use Windows 10 or 11 x64 or ARM64.
goto :failed
:amd64
set "cpu=x86_64"
set "expected=f9dad5bbd14035202bf9598e2032ac15d3036b6ab3e1acaaa13d3f9986168b82"
goto :begin
:arm64
set "cpu=aarch64"
set "expected=4b3ad08eb81c6a92a6f2311f2acaf9c38f00e2c73c87c7985c4a42d6062bfc2c"
:begin
echo Installing Meowfishing Macro for Windows %arch%...
set "root=%LOCALAPPDATA%\Programs\MeowfishingMacro"
set "stage=%root%\build-%RANDOM%-%RANDOM%"
mkdir "%stage%" || goto :failed
set "archive=%stage%\runtime.tar.gz"
set "url=https://github.com/astral-sh/python-build-standalone/releases/download/20261211/cpython-3.12.16%%2B20261211-%cpu%-pc-windows-msvc-install_only.tar.gz"
curl.exe --proto "=https" --proto-redir "=https" --fail --location --show-error --retry 3 --connect-timeout 20 -o "%archive%" "%url%" || goto :failed
powershell.exe -NoProfile -NonInteractive -Command "if ([BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash([IO.File]::OpenRead($env:archive))).Replace('-','') -ne $env:expected) {throw 'Python download failed SHA-256 verification'}" || goto :failed
tar.exe -xzf "%archive%" -C "%stage%" || goto :failed
del /q "%archive%"
"%stage%\python\python.exe" -I -B "%src%setup_windows.py" "%stage%" "%arch%" "%~1" || goto :failed
exit /b 0
:incomplete
echo Extract all the project files before starting setup.
:failed
echo Installation failed. Check the message above.
if /i not "%~1"=="--no-launch" if /i not "%~1"=="--update" pause
exit /b 1
