@echo off
chcp 65001 >nul
title 校園助手 - 後台（只在本機）
cd /d "%~dp0"

rem 後台只聽 127.0.0.1:8502：只有這台電腦開得到，外網通道（start_public.bat）只接到 8501 的 App
set "PORT=8502"
echo 後台網址：http://localhost:%PORT%
echo 關掉這個視窗 = 關閉後台
python -m streamlit run admin.py --server.port %PORT% --server.address 127.0.0.1 --browser.gatherUsageStats false
