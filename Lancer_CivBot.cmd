@echo off
setlocal
cd /d "%~dp0python"
set "PY=%USERPROFILE%\AppData\Local\Python\pythoncore-3.14-64\python.exe"
if not exist "%PY%" set "PY=python"
set "PYTHONUTF8=1"
echo 1. Tester le modele en simulation
echo 2. Lire la capitale dans Civ VI sans jouer
echo 3. LAN experimental - necessite FireTuner disponible en LAN
echo 4. RECOMMANDE - solo, vitesse En ligne, 60 tours
echo 5. Quitter
echo 6. AUTO - lancer Civ VI, jouer 60 tours et apprendre du rapport
choice /c 123456 /n /m "Choix : "
if errorlevel 6 goto auto
if errorlevel 5 exit /b
if errorlevel 4 goto solo
if errorlevel 3 goto live
if errorlevel 2 goto probe
"%PY%" -u -m training.train --dummy --eval checkpoints\simulation\capital_v1.zip
goto done
:probe
"%PY%" -u -m training.train --probe
goto done
:live
echo Utiliser une partie de test. Ctrl+C pour arreter.
"%PY%" -u -m training.train --live --lan --steps 60
goto done
:auto
"%PY%" -u -m training.train --live --auto --steps 60
goto done
:solo
"%PY%" -u -m training.train --live --solo-online --steps 60
:done
pause
