Unicode true
!include FileFunc.nsh
!include WinMessages.nsh
; Decode files independently so upgrades can skip the bytes already on disk.
SetCompressor zlib
RequestExecutionLevel user
Name "数字生命"
Caption "数字生命"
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

Var AppHome
Var UnpackLock
Var ExistingPayload
Var Preparing
Var OutputDirectory
Var Marked
Var MarkerTime
Var PreviousPayload
Var FileInfo
Var HashProvider
Var HashBuffer
Var StartupWindow
Var StartupHandoff

!macro PayloadFile index name directory length digest
  StrCmp $ExistingPayload 0 payload_needed_${index}
  StrCpy $0 "$INSTDIR\${name}"
  StrCpy $1 "${length}"
  StrCpy $2 "${digest}"
  StrCpy $3 $Marked
  Call PayloadMatches
  Pop $0
  StrCmp $0 1 payload_done_${index}
payload_needed_${index}:
  StrCmp $Preparing 1 payload_directory_${index}
  Call BeginPreparation
payload_directory_${index}:
  StrCmp $OutputDirectory "${directory}" payload_previous_${index}
  ClearErrors
  SetOutPath "$INSTDIR\${directory}"
  IfErrors extractFailed
  StrCpy $OutputDirectory "${directory}"
payload_previous_${index}:
  StrCmp $PreviousPayload "" payload_extract_${index}
  StrCpy $0 "$PreviousPayload\${name}"
  StrCpy $1 "${length}"
  StrCpy $2 "${digest}"
  StrCpy $3 0
  Call PayloadMatches
  Pop $0
  StrCmp $0 1 0 payload_extract_${index}
  System::Call 'kernel32::CopyFileW(w "$PreviousPayload\${name}", w "$INSTDIR\${name}", i 0) i.r0'
  StrCmp $0 0 0 payload_done_${index}
payload_extract_${index}:
  ClearErrors
  File "${DL_STAGE}\${name}"
  IfErrors extractFailed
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
  System::Call 'kernel32::SetEnvironmentVariableW(w "DL_PORTABLE_WINDOW_HANDOFF", p 0) i'
  ClearErrors
  CreateDirectory "$INSTDIR"
  IfErrors failed
  ; 安装文件夹即应用目录。不同目录可分别运行，同目录只允许一个解包进程。
  System::Call 'kernel32::CreateFileW(w "$INSTDIR\unpack.lock", i 0x40010000, i 0, p 0, i 4, i 0x04000100, p 0) p.r7 ?e'
  Pop $8
  StrCmp $7 -1 locked
  StrCpy $UnpackLock $7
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
  StrCpy $7 0
  ClearErrors
  FindFirst $4 $5 "$AppHome\app\*"
  IfErrors done
next:
  StrCmp $5 "${DL_VERSION}" skip
  StrCmp $5 ".." skip
  StrCmp $5 "." skip
  System::Call 'kernel32::GetFileAttributesExW(w "$AppHome\app\$5\payload.ready", i 0, p $FileInfo) i.r6'
  StrCmp $6 1 0 skip
  System::Call '*$FileInfo(i, i, i, i, i, l .r8)'
  System::Int64Op $8 > $7
  Pop $9
  StrCmp $9 1 0 skip
  StrCpy $7 $8
  StrCpy $PreviousPayload "$AppHome\app\$5"
skip:
  FindNext $4 $5
  IfErrors close next
close:
  FindClose $4
done:
  ClearErrors
FunctionEnd

Function DetectExistingPayload
  ; Discover leftover files only after taking the lock. A clean directory needs no per-file probes.
  StrCpy $ExistingPayload 0
  ClearErrors
  FindFirst $4 $5 "$INSTDIR\*"
  IfErrors done
next:
  StrCmp $5 "." skip
  StrCmp $5 ".." skip
  StrCmp $5 "unpack.lock" skip
  StrCpy $ExistingPayload 1
  Goto close
skip:
  FindNext $4 $5
  IfErrors close next
close:
  FindClose $4
done:
  ClearErrors
FunctionEnd

Function ReadMarker
  StrCpy $Marked 0
  ClearErrors
  FileOpen $0 "$INSTDIR\payload.ready" r
  IfErrors done
  FileRead $0 $1
  FileClose $0
  StrCmpS $1 "${DL_VERSION} ${DL_PAYLOAD_ID}" 0 done
  System::Call 'kernel32::GetFileAttributesExW(w "$INSTDIR\payload.ready", i 0, p $FileInfo) i.r6'
  StrCmp $6 1 0 done
  System::Call '*$FileInfo(i, i, i, i, i, l .r5)'
  StrCpy $MarkerTime $5
  StrCpy $Marked 1
done:
  ClearErrors
FunctionEnd

Function BeginPreparation
  Call ShowStartupWindow
  Delete "$INSTDIR\payload.ready"
  IfFileExists "$INSTDIR\payload.ready" failed
  StrCpy $Preparing 1
  Call FindPreviousPayload
  Return
failed:
  Call PrepareFailed
FunctionEnd

Function ShowStartupWindow
  StrCmp $StartupWindow "" 0 done
  InitPluginsDir
  Banner::show /NOUNLOAD /set 1030 "正在准备运行文件…" "数字生命"
  Banner::getWindow
  Pop $StartupWindow
  StrCmp $StartupWindow 0 done
  ; 每次启动使用不同的交接文件。应用显示窗口后，关闭临时提示。
  StrCpy $StartupHandoff "$PLUGINSDIR\window-handoff"
  System::Call 'kernel32::SetEnvironmentVariableW(w "DL_PORTABLE_WINDOW_HANDOFF", w "$StartupHandoff") i.r0'
  StrCmp $0 1 done
  StrCpy $StartupHandoff ""
done:
FunctionEnd

Function WaitForApplicationWindow
  StrCmp $StartupWindow "" done
  Banner::getWindow
  Pop $StartupWindow
  StrCmp $StartupWindow 0 done
  GetDlgItem $0 $StartupWindow 1030
  SendMessage $0 ${WM_SETTEXT} 0 "STR:正在打开主窗口…"
  StrCmp $StartupHandoff "" close
  StrCpy $0 0
wait:
  IfFileExists "$StartupHandoff" close
  IntCmp $0 600 timeout 0 timeout
  Sleep 100
  IntOp $0 $0 + 1
  Goto wait
timeout:
  Banner::destroy
  MessageBox MB_OK|MB_ICONSTOP "运行文件已准备好，但数字生命窗口启动超时。请重新打开应用，或检查资料目录中的 startup.log。"
  SetErrorLevel 1
  Quit
close:
  Banner::destroy
done:
FunctionEnd

; $0 absolute path, $1 expected length, $2 base64 SHA-256, $3 fast path for a marked payload.
; A file in an unmarked or older payload is reused only if its contents match.
Function PayloadMatches
  StrCpy $9 0
  System::Call 'kernel32::GetFileAttributesExW(w r0, i 0, p $FileInfo) i.r6'
  StrCmp $6 1 0 done
  ; WIN32_FILE_ATTRIBUTE_DATA: attributes, three FILETIMEs, then high/low size.
  System::Call '*$FileInfo(i .r6, i, i, i, i, l .r5, i .r7, i .r8)'
  IntOp $6 $6 & 0x10
  StrCmp $6 0 0 done
  StrCmp $7 0 0 done
  StrCmp $8 $1 0 done
  StrCmp $3 1 0 verifyHash
  System::Int64Op $5 > $MarkerTime
  Pop $6
  StrCmp $6 0 matches
verifyHash:
  System::Call 'kernel32::CreateFileW(w r0, i 0x80000000, i 7, p 0, i 3, i 0x08000000, p 0) p.r4'
  StrCmp $4 -1 done
  StrCmp $HashProvider "" 0 hash
  System::Call 'advapi32::CryptAcquireContextW(*p .r5, p 0, p 0, i 24, i 0xf0000000) i.r6'
  StrCmp $6 1 0 closeFile
  StrCpy $HashProvider $5
  System::Alloc 1048576
  Pop $HashBuffer
hash:
  StrCmp $HashBuffer 0 closeFile
  System::Call 'advapi32::CryptCreateHash(p $HashProvider, i 0x800c, p 0, i 0, *p .r5) i.r6'
  StrCmp $6 1 0 closeFile
read:
  System::Call 'kernel32::ReadFile(p r4, p $HashBuffer, i 1048576, *i .r7, p 0) i.r6'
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
closeFile:
  System::Call 'kernel32::CloseHandle(p r4) i'
  Goto done
matches:
  StrCpy $9 1
done:
  Push $9
  ClearErrors
FunctionEnd

Function PrepareFailed
  StrCmp $StartupWindow "" +2
  Banner::destroy
  MessageBox MB_OK|MB_ICONSTOP "无法在 EXE 所在目录准备运行文件。请确认该文件夹可写且有足够空间。$\r$\n$AppHome"
  SetErrorLevel 1
  Quit
FunctionEnd

Section
  ; Allocate WIN32_FILE_ATTRIBUTE_DATA once and inspect file metadata without opening each file.
  System::Alloc 36
  Pop $FileInfo
  StrCmp $FileInfo 0 extractFailed
  Call ReadMarker
  StrCmp $Marked 1 checkExisting
  Call ShowStartupWindow
checkExisting:
  Call DetectExistingPayload
  !verbose push
  !verbose 2
  !include "${DL_FILE_PREPARE}"
  !verbose pop
  StrCmp $Preparing 1 writeMarker
  StrCmp $Marked 1 launch
writeMarker:
  ClearErrors
  FileOpen $0 "$INSTDIR\payload.ready" w
  IfErrors extractFailed
  FileWrite $0 "${DL_VERSION} ${DL_PAYLOAD_ID}"
  FileClose $0
  IfErrors extractFailed
launch:
  System::Free $FileInfo
  StrCmp $HashProvider "" +3
  System::Call 'advapi32::CryptReleaseContext(p $HashProvider, i 0) i'
  System::Free $HashBuffer
  SetOutPath "$INSTDIR"
  ClearErrors
  Exec '"$INSTDIR\runtime\python\pythonw.exe" "$INSTDIR\portable_windows.py"'
  IfErrors extractFailed
  System::Call 'kernel32::CloseHandle(p $UnpackLock) i'
  Call WaitForApplicationWindow
  Goto complete

extractFailed:
  Delete "$INSTDIR\payload.ready"
  System::Call 'kernel32::CloseHandle(p $UnpackLock) i'
  Call PrepareFailed
complete:
SectionEnd
