@echo off
title Lancement des gestes
set "D=%PUBLIC%\JarvisGestes"
set "UV_CACHE_DIR=%D%\cache"
set "UV_PYTHON_INSTALL_DIR=%D%\python"
if not exist "%~dp0jarvis_gestes.py" (
  echo Le fichier jarvis_gestes.py doit etre dans le meme dossier que ce fichier.
  goto fin
)
if not exist "%D%" mkdir "%D%"
if not exist "%D%\jarvis_gestes.py" copy "%~dp0jarvis_gestes.py" "%D%\" >nul
if exist "%D%\pret.txt" goto lancer
echo Premiere installation : quelques minutes, une seule fois...
if not exist "%D%\uv.exe" (
  curl.exe -fL -o "%D%\uv.zip" https://github.com/astral-sh/uv/releases/latest/download/uv-x86_64-pc-windows-msvc.zip || goto erreur
  tar.exe -xf "%D%\uv.zip" -C "%D%" || goto erreur
)
"%D%\uv.exe" venv --clear --python 3.12 --managed-python "%D%\env" || goto erreur
"%D%\uv.exe" pip install --python "%D%\env\Scripts\python.exe" mediapipe==0.10.21 msvc-runtime || goto erreur
echo ok>"%D%\pret.txt"
:lancer
rem Fermer les gestes deja ouverts, puis lancer la version installee (Jarvis la met a jour tout seul).
powershell -NoProfile -Command "Get-Process python,pythonw -ErrorAction SilentlyContinue | Where-Object { $_.Path -like '*\JarvisGestes\*' } | Stop-Process -Force"
timeout /t 2 /nobreak >nul
cd /d "%D%"
start "" "%D%\env\Scripts\pythonw.exe" jarvis_gestes.py
exit /b
:erreur
echo.
echo L'installation a echoue. Envoie une capture de cette fenetre a Claude.
:fin
pause
