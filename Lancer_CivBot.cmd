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
echo 6. AUTO - preset BOT, jouer 60 tours et apprendre du rapport
echo 7. BOUCLE - preset BOT, sauvegarder au tour 1 et rejouer jusqu'a Ctrl+C
echo 8. BASSIN - entrainer hors jeu, 1024 parties par lots de 16
echo 9. Tester le candidat de Bassin dans Civ VI, sans modifier le modele
echo V. BASSIN V2 - calibrage sur les rapports et 256 parties hors jeu
echo H. HYBRIDE - alterner Bassin V2 et Civ VI sur BOT jusqu'a Ctrl+C
echo M. CONTINENTS - entrainer Bassin V2 sur 256 nouvelles cartes hors jeu
echo O. OBSERVATION - meme sauvegarde solo T1, bot actuel 2 x 60 tours, sans apprentissage
choice /c 123456789VHMO /n /m "Choix : "
if errorlevel 13 goto observation
if errorlevel 12 goto continents
if errorlevel 11 goto hybrid
if errorlevel 10 goto bassinV2
if errorlevel 9 goto ecoTest
if errorlevel 8 goto eco
if errorlevel 7 goto loop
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
:observation
"%PY%" -u -m training.observe
goto done
:continents
"%PY%" -u -m training.continents
goto done
:hybrid
echo 1 entrainement et 6 validations dans Civ VI par cycle. Ctrl+C pour arreter.
"%PY%" -u -m training.hybrid --cycles 0 --continue-cycle
goto done
:bassinV2
"%PY%" -u -m training.hybrid --offline
goto done
:eco
"%PY%" -u -m training.eco
goto done
:ecoTest
"%PY%" -u -m training.train --live --auto --steps 60 --eco-test
goto done
:loop
"%PY%" -u -m training.train --live --auto --steps 60 --attempts 0
goto done
:auto
"%PY%" -u -m training.train --live --auto --steps 60
goto done
:solo
"%PY%" -u -m training.train --live --solo-online --steps 60
:done
pause
