Unicode true
!include WinMessages.nsh
SetCompressor /SOLID lzma
SetCompressorDictSize 32
RequestExecutionLevel user
Name "数字生命"
Caption "数字生命"
SubCaption 3 " · 正在解包运行文件"
SubCaption 4 " · 正在启动"
Icon "digital-life.ico"
VIProductVersion "${DL_VERSION}.0"
VIFileVersion "${DL_VERSION}.0"
VIAddVersionKey /LANG=1033 "ProductName" "数字生命"
VIAddVersionKey /LANG=1033 "FileDescription" "数字生命便携版"
VIAddVersionKey /LANG=1033 "CompanyName" "Digital Life"
VIAddVersionKey /LANG=1033 "LegalCopyright" "Copyright (c) 2026 shiina-makotsu and Digital Life contributors"
VIAddVersionKey /LANG=1033 "FileVersion" "${DL_VERSION}"
VIAddVersionKey /LANG=1033 "ProductVersion" "${DL_VERSION}"
VIAddVersionKey /LANG=1033 "OriginalFilename" "digital-life-${DL_VERSION}-windows-x86_64-portable.exe"
OutFile "${DL_OUTPUT}"
SilentInstall silent
AutoCloseWindow true
ShowInstDetails nevershow
BrandingText " "
CompletedText "运行文件已就绪"
LangString ^Extract 1033 "正在解包："
Page instfiles "" UnpackWindow

Var AppHome
Var UnpackLock
Var Unpacking

Function .onInit
  ; 已校验的内置更新会从缓存启动，并继承原来的应用目录。
  ReadEnvStr $AppHome "DL_PORTABLE_HOME"
  StrCmp $AppHome "" 0 resolved
  StrCpy $AppHome "$EXEDIR"
  System::Call 'kernel32::SetEnvironmentVariableW(w "DL_PORTABLE_ENTRY_EXE", w "$EXEPATH") i'
resolved:
  StrCpy $INSTDIR "$AppHome\app\${DL_VERSION}"
  System::Call 'kernel32::SetEnvironmentVariableW(w "DL_PORTABLE_HOME", w "$AppHome") i'
  ClearErrors
  CreateDirectory "$INSTDIR"
  IfErrors failed
  ; 安装文件夹即应用目录。不同目录可分别运行，同目录只允许一个解包进程。
  System::Call 'kernel32::CreateFileW(w "$INSTDIR\unpack.lock", i 0x40010000, i 0, p 0, i 4, i 0x04000100, p 0) p.r7 ?e'
  Pop $8
  StrCmp $7 -1 locked
  StrCpy $UnpackLock $7
  IfFileExists "$INSTDIR\payload.ready" 0 unpack
  !verbose push
  !verbose 2
  !include "${DL_FILE_CHECKS}"
  !verbose pop
  Return
unpack:
  StrCpy $Unpacking 1
  SetSilent normal
  Return
locked:
  StrCmp $8 32 alreadyRunning
  StrCmp $8 5 0 failed
  ; 另一个进程的删除即关闭文件锁，在 Windows 上也可能返回 5。
  IfFileExists "$INSTDIR\unpack.lock" alreadyRunning failed
alreadyRunning:
  Quit
failed:
  Call PrepareFailed
FunctionEnd

Function UnpackWindow
  GetDlgItem $0 $HWNDPARENT 1
  ShowWindow $0 ${SW_HIDE}
  GetDlgItem $0 $HWNDPARENT 2
  ShowWindow $0 ${SW_HIDE}
  GetDlgItem $0 $HWNDPARENT 3
  ShowWindow $0 ${SW_HIDE}
FunctionEnd

Function PrepareFailed
  MessageBox MB_OK|MB_ICONSTOP "无法在 EXE 所在目录准备运行文件。请确认该文件夹可写且有足够空间。$\r$\n$AppHome"
  SetErrorLevel 1
  Quit
FunctionEnd

Section
  StrCmp $Unpacking 1 0 launch
  Delete "$INSTDIR\payload.ready"
  IfFileExists "$INSTDIR\payload.ready" extractFailed
  SetOutPath "$INSTDIR"
  SetDetailsPrint textonly
  DetailPrint "正在准备数字生命的运行文件…"
  ClearErrors
  File /r "${DL_STAGE}\*"
  IfErrors extractFailed
  FileOpen $0 "$INSTDIR\payload.ready" w
  IfErrors extractFailed
  FileWrite $0 "${DL_VERSION}"
  FileClose $0
  IfErrors extractFailed
launch:
  SetOutPath "$INSTDIR"
  ClearErrors
  Exec '"$INSTDIR\runtime\python\pythonw.exe" "$INSTDIR\portable_windows.py"'
  IfErrors extractFailed
  System::Call 'kernel32::CloseHandle(p $UnpackLock) i'
  Goto complete

extractFailed:
  Delete "$INSTDIR\payload.ready"
  System::Call 'kernel32::CloseHandle(p $UnpackLock) i'
  Call PrepareFailed
complete:
SectionEnd
