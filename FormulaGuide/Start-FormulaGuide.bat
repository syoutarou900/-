@echo off
chcp 932 >nul
cd /d %~dp0
echo ========================================
echo  コード・数式の意味翻訳（FormulaGuide）の起動
echo  本体 EXE は FormulaGuide.exe を探します
echo ========================================
if exist FormulaGuide.exe (
  start "" FormulaGuide.exe
  exit /b 0
)
if exist FormulaGuide\FormulaGuide.exe (
  start "" FormulaGuide\FormulaGuide.exe
  exit /b 0
)
echo [エラー] FormulaGuide.exe が見つかりません。
echo ZIPファイルをすべて展開してから実行してください。
pause
exit /b 1
