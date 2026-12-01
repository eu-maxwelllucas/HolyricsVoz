@echo off
title Inicializador Holyrics + Voz

echo Abrindo o Holyrics...
start "" "C:\Holyrics\Holyrics.exe"

echo Aguardando o Holyrics carregar (10 segundos)...
timeout /t 10 /nobreak > nul

echo Iniciando o Reconhecimento de Voz minimizado...
cd /d "C:\HolyricsVoz\dist\HolyricsVoz"
start "" /min "HolyricsVoz.exe"

exit
