@echo off
setlocal
pushd "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3 -m venv .venv
  if errorlevel 1 goto erro
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto erro
if exist "ffmpeg\bin\ffmpeg.exe" set "PATH=%CD%\ffmpeg\bin;%PATH%"
where ffmpeg >nul 2>nul
if errorlevel 1 (
  echo FFmpeg nao encontrado. Veja a instalacao portatil no README.md.
  goto erro
)
".venv\Scripts\python.exe" -m unittest discover -s tests -v
if errorlevel 1 goto erro
".venv\Scripts\python.exe" gerar_m3u.py --output . --workers 4 --timeout 40
if errorlevel 1 goto erro
echo Listas e relatorio atualizados. Abra tv.m3u ou lista_confirmada.m3u.
popd
pause
exit /b 0
:erro
echo Nao foi possivel concluir. Consulte a mensagem acima.
popd
pause
exit /b 1
