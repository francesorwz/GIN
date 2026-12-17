@echo off
setlocal
cd /d "%~dp0"
echo GIN 2 - D3D12, DLSS, Streamline e SDL3
echo Este passo requer internet. Nao inicia o jogo.
set "shell=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
if exist "%ProgramFiles%\PowerShell\7\pwsh.exe" set "shell=%ProgramFiles%\PowerShell\7\pwsh.exe"
"%shell%" -NoProfile -File "%~dp0bancada\scripts\get-runtimes.ps1" -Destination "%~dp0bancada" -Components D3D12,DLSS,Streamline,SDL3
if errorlevel 1 (
 echo Falha. Confira o aviso acima antes de tentar de novo.
 pause
 exit /b 1
)
echo Bibliotecas verificadas. Abra GIN Hub.exe e verifique a instalacao.
pause
