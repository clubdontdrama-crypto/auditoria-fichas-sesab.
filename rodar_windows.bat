@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
echo Auditoria de fichas SESAB
echo.

where py >nul 2>&1
if %errorlevel%==0 (
    set "PY=py -3"
) else (
    set "PY=python"
)

if not exist ".venv\Scripts\python.exe" (
    echo Criando ambiente virtual...
    %PY% -m venv .venv
    if errorlevel 1 (
        echo Nao foi possivel criar o ambiente. Instale Python 3.11 ou superior e tente de novo.
        pause
        exit /b 1
    )
)

call ".venv\Scripts\activate.bat"
python -m pip install --upgrade pip
pip install -r requirements.txt
if errorlevel 1 (
    echo Falha ao instalar dependencias.
    pause
    exit /b 1
)

if not exist ".env" (
    copy ".env.example" ".env" >nul
    echo Arquivo .env criado. Preencha as chaves se for usar a leitura automatica e o Google.
)

echo.
echo Abrindo o painel no navegador...
echo Primeiro acesso: login admin / senha admin123
echo.
python -m streamlit run app.py
pause
