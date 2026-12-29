@echo off
chcp 65001 >nul
echo ============================================================
echo   EMENDARE — BATERIA DE TESTES AUTOMATIZADOS (PLAYWRIGHT)
echo ============================================================
echo.
python -c "import playwright" 2>nul
if errorlevel 1 (
    echo Instalando Playwright pela primeira vez...
    pip install playwright
    playwright install chromium
)
echo.
echo Iniciando testes visiveis em modo simulado (sem alterar planilha)...
python teste_emendare_playwright.py --visivel
echo.
pause
