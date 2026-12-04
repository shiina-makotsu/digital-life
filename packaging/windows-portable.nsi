Unicode true
SetCompressor /SOLID lzma
SetCompressorDictSize 32
RequestExecutionLevel user
Name "数字生命"
OutFile "${DL_OUTPUT}"
InstallDir "$LOCALAPPDATA\DigitalLife"
ShowInstDetails nevershow
AutoCloseWindow true
Page instfiles
LoadLanguageFile "${NSISDIR}\Contrib\Language files\SimpChinese.nlf"

Var AppHome

Function .onInit
  ReadEnvStr $AppHome "DIGITAL_LIFE_PORTABLE_HOME"
  StrCmp $AppHome "" 0 +2
    StrCpy $AppHome "$LOCALAPPDATA\DigitalLife"
  StrCpy $INSTDIR "$AppHome\app\${DL_VERSION}"
  IfFileExists "$INSTDIR\payload.ready" 0 firstRun
  IfFileExists "$INSTDIR\runtime\python\pythonw.exe" 0 firstRun
  SetSilent silent
  Return

firstRun:
  IfSilent done
  MessageBox MB_OKCANCEL|MB_ICONINFORMATION "首次启动会准备本机运行文件和角色资料。请点击确定继续。" IDOK done
  Abort
done:
FunctionEnd

Section
  System::Call 'kernel32::CreateMutexW(p0, i0, w "Local\DigitalLife.Portable.${DL_VERSION}") p.r7 ?e'
  Pop $8
  StrCmp $8 183 busy
  IfFileExists "$INSTDIR\payload.ready" 0 unpack
  IfFileExists "$INSTDIR\runtime\python\pythonw.exe" launch
unpack:
  SetOutPath "$INSTDIR"
  ClearErrors
  File /r "${DL_STAGE}\*.*"
  IfErrors failed
  FileOpen $0 "$INSTDIR\payload.ready" w
  IfErrors failed
  FileWrite $0 "${DL_VERSION}"
  FileClose $0
launch:
  SetOutPath "$INSTDIR"
  ClearErrors
  Exec '"$INSTDIR\runtime\python\pythonw.exe" "$INSTDIR\portable_windows.py"'
  IfErrors failed
  Goto complete

busy:
  IfSilent +2
  MessageBox MB_OK|MB_ICONINFORMATION "数字生命正在准备，请等控制台打开。"
  SetErrorLevel 2
  Goto complete

failed:
  Delete "$INSTDIR\payload.ready"
  IfSilent +2
  MessageBox MB_OK|MB_ICONSTOP "运行文件准备失败，请检查用户目录可用空间后重试。"
  SetErrorLevel 1
complete:
SectionEnd
