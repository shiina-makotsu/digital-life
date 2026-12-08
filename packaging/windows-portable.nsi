Unicode true
!include WinMessages.nsh
!include FileFunc.nsh
SetCompressor lzma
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
Var UnpackTotal
Var UnpackDone
Var ReusedFiles
Var ExtractedFiles
Var Marked
Var MarkerTime
Var PreviousPayload
Var HashProvider
Var HashBuffer
Var ProgressBar
Var ProgressText

!macro PayloadPlan name length digest
  StrCpy $0 "$INSTDIR\${name}"
  StrCpy $1 "${length}"
  StrCpy $2 "${digest}"
  StrCpy $3 $Marked
  Call PayloadMatches
  Pop $0
  StrCmp $0 1 +2
  IntOp $UnpackTotal $UnpackTotal + 1
  Push $0
!macroend

!macro PayloadFile index name directory length digest
  Pop $0
  StrCmp $0 1 payload_done_${index}
  SetOutPath "$INSTDIR\${directory}"
  IfErrors extractFailed
  StrCmp $PreviousPayload "" payload_extract_${index}
  StrCpy $0 "$PreviousPayload\${name}"
  StrCpy $1 "${length}"
  StrCpy $2 "${digest}"
  StrCpy $3 0
  Call PayloadMatches
  Pop $0
  StrCmp $0 1 0 payload_extract_${index}
  System::Call 'kernel32::CopyFileW(w "$PreviousPayload\${name}", w "$INSTDIR\${name}", i 0) i.r0'
  StrCmp $0 0 payload_extract_${index}
  IntOp $ReusedFiles $ReusedFiles + 1
  Goto payload_prepared_${index}
payload_extract_${index}:
  ClearErrors
  File "${DL_STAGE}\${name}"
  IfErrors extractFailed
  IntOp $ExtractedFiles $ExtractedFiles + 1
payload_prepared_${index}:
  IntOp $UnpackDone $UnpackDone + 1
  Call ShowProgress
payload_done_${index}:
!macroend

Function .onInit
  ; 已校验的内置更新会从缓存启动，并继承原来的应用目录。
  ReadEnvStr $AppHome "DL_PORTABLE_HOME"
  StrCmp $AppHome "" 0 resolved
  Call ResolveAppHome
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
  StrCpy $UnpackTotal 0
  StrCpy $UnpackDone 0
  StrCpy $ReusedFiles 0
  StrCpy $ExtractedFiles 0
  StrCpy $Marked 0
  System::Call 'kernel32::CreateFileW(w "$INSTDIR\payload.ready", i 0x80, i 7, p 0, i 3, i 0, p 0) p.r4'
  StrCmp $4 -1 markerChecked
  System::Call 'kernel32::GetFileTime(p r4, p 0, p 0, *l .r5) i.r6'
  System::Call 'kernel32::CloseHandle(p r4) i'
  StrCmp $6 1 0 markerChecked
  StrCpy $MarkerTime $5
  StrCpy $Marked 1
markerChecked:
  StrCpy $HashProvider 0
  StrCpy $HashBuffer 0
  !verbose push
  !verbose 2
  !include "${DL_FILE_CHECKS}"
  !verbose pop
  StrCmp $UnpackTotal 0 noUnpack
  Call FindPreviousPayload
  SetSilent normal
noUnpack:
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

Function ResolveAppHome
  StrCpy $AppHome "$EXEDIR"
checkParent:
  ${GetParent} "$AppHome" $0
  ${GetFileName} "$0" $1
  StrCmp $1 "app" 0 done
  IfFileExists "$AppHome\payload.ready" 0 done
  IfFileExists "$AppHome\portable_windows.py" 0 done
  ; EXE 也可以放在旧版解包目录内。向上找到原程序与资料共用的目录。
  StrCmp $PreviousPayload "" 0 +2
  StrCpy $PreviousPayload "$AppHome"
  ${GetParent} "$0" $AppHome
  GetFullPathName $AppHome "$AppHome\."
  Goto checkParent
done:
FunctionEnd

Function FindPreviousPayload
  StrCmp $PreviousPayload "$INSTDIR" 0 +2
  StrCpy $PreviousPayload ""
  StrCmp $PreviousPayload "" 0 done
  FindFirst $4 $5 "$AppHome\app\*"
  IfErrors done
next:
  StrCmp $5 "${DL_VERSION}" skip
  StrCmp $5 ".." skip
  StrCmp $5 "." skip
  IfFileExists "$AppHome\app\$5\payload.ready" 0 skip
  StrCpy $PreviousPayload "$AppHome\app\$5"
  Goto close
skip:
  FindNext $4 $5
  IfErrors close next
close:
  FindClose $4
done:
  ClearErrors
FunctionEnd

; $0 absolute path, $1 expected length, $2 base64 SHA-256, $3 fast path for a marked payload.
; A file in an unmarked or older payload is reused only if its contents match.
Function PayloadMatches
  StrCpy $9 0
  System::Call 'kernel32::CreateFileW(w r0, i 0x80000000, i 7, p 0, i 3, i 0x08000000, p 0) p.r4'
  StrCmp $4 -1 done
  System::Call 'kernel32::GetFileSizeEx(p r4, *l .r5) i.r6'
  StrCmp $6 1 0 closeFile
  StrCmp $5 $1 0 closeFile
  StrCmp $3 1 0 verifyHash
  System::Call 'kernel32::GetFileTime(p r4, p 0, p 0, *l .r5) i.r6'
  StrCmp $6 1 0 verifyHash
  System::Int64Op $5 > $MarkerTime
  Pop $6
  StrCmp $6 0 matches
verifyHash:
  StrCmp $HashProvider 0 0 hash
  System::Call 'advapi32::CryptAcquireContextW(*p .r5, p 0, p 0, i 24, i 0xf0000000) i.r6'
  StrCmp $6 1 0 closeFile
  StrCpy $HashProvider $5
  System::Alloc 65536
  Pop $HashBuffer
hash:
  System::Call 'advapi32::CryptCreateHash(p $HashProvider, i 0x800c, p 0, i 0, *p .r5) i.r6'
  StrCmp $6 1 0 closeFile
read:
  System::Call 'kernel32::ReadFile(p r4, p $HashBuffer, i 65536, *i .r7, p 0) i.r6'
  StrCmp $6 1 0 destroyHash
  StrCmp $7 0 compareHash
  System::Call 'advapi32::CryptHashData(p r5, p $HashBuffer, i r7, i 0) i.r6'
  StrCmp $6 1 read destroyHash
compareHash:
  System::Call 'advapi32::CryptGetHashParam(p r5, i 2, p $HashBuffer, *i 32, i 0) i.r6'
  StrCmp $6 1 0 destroyHash
  System::Call 'crypt32::CryptBinaryToStringW(p $HashBuffer, i 32, i 0x40000001, w .r7, *i 45) i.r6'
  StrCmp $6 1 0 destroyHash
  StrCmpS $7 $2 0 destroyHash
  StrCpy $9 1
destroyHash:
  System::Call 'advapi32::CryptDestroyHash(p r5) i'
  Goto closeFile
matches:
  StrCpy $9 1
closeFile:
  System::Call 'kernel32::CloseHandle(p r4) i'
done:
  Push $9
  ClearErrors
FunctionEnd

Function UnpackWindow
  System::Call 'user32::SetWindowTextW(p $HWNDPARENT, w "数字生命 · 正在准备运行文件") i'
  GetDlgItem $0 $HWNDPARENT 1
  ShowWindow $0 ${SW_HIDE}
  GetDlgItem $0 $HWNDPARENT 2
  ShowWindow $0 ${SW_HIDE}
  GetDlgItem $0 $HWNDPARENT 3
  ShowWindow $0 ${SW_HIDE}
  FindWindow $0 "#32770" "" $HWNDPARENT
  GetDlgItem $1 $0 1004
  ShowWindow $1 ${SW_HIDE}
  GetDlgItem $1 $0 1006
  ShowWindow $1 ${SW_HIDE}
  SendMessage $1 ${WM_GETFONT} 0 0 $2
  System::Call '*(i 8, i 20, i 248, i 34) p.r1'
  System::Call 'user32::MapDialogRect(p r0, p r1) i'
  System::Call '*$1(i .r3, i .r4, i .r5, i .r6)'
  IntOp $5 $5 - $3
  IntOp $6 $6 - $4
  System::Call 'user32::CreateWindowExW(i 0, w "msctls_progress32", p 0, i 0x50000001, i r3, i r4, i r5, i r6, p r0, p 1210, p 0, p 0) p.s'
  Pop $ProgressBar
  IntOp $4 $4 + $6
  IntOp $4 $4 + 8
  IntOp $6 $6 * 2
  System::Call 'user32::CreateWindowExW(i 0, w "STATIC", p 0, i 0x50000000, i r3, i r4, i r5, i r6, p r0, p 1211, p 0, p 0) p.s'
  Pop $ProgressText
  System::Free $1
  SendMessage $ProgressText ${WM_SETFONT} $2 1
  SendMessage $ProgressBar 0x406 0 100
  System::Call 'uxtheme::SetWindowTheme(p $ProgressBar, w "", w "") i'
  Call ShowProgress
FunctionEnd

Function ShowProgress
  IntOp $0 $UnpackDone * 100
  IntOp $0 $0 / $UnpackTotal
  SendMessage $ProgressBar 0x402 $0 0
  System::Call 'user32::SetWindowTextW(p $ProgressText, w "$0% · $UnpackDone / $UnpackTotal$\r$\n复用旧版 $ReusedFiles 个 · 解包 $ExtractedFiles 个") i'
FunctionEnd

Function PrepareFailed
  MessageBox MB_OK|MB_ICONSTOP "无法在 EXE 所在目录准备运行文件。请确认该文件夹可写且有足够空间。$\r$\n$AppHome"
  SetErrorLevel 1
  Quit
FunctionEnd

Section
  StrCmp $UnpackTotal 0 ensureMarker
  Delete "$INSTDIR\payload.ready"
  IfFileExists "$INSTDIR\payload.ready" extractFailed
  ClearErrors
  !verbose push
  !verbose 2
  !include "${DL_FILE_PREPARE}"
  !verbose pop
ensureMarker:
  IfFileExists "$INSTDIR\payload.ready" launch
  ClearErrors
  FileOpen $0 "$INSTDIR\payload.ready" w
  IfErrors extractFailed
  FileWrite $0 "${DL_VERSION}"
  FileClose $0
  IfErrors extractFailed
launch:
  StrCmp $HashProvider 0 +3
  System::Call 'advapi32::CryptReleaseContext(p $HashProvider, i 0) i'
  System::Free $HashBuffer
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
