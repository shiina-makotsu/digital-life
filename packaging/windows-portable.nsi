Unicode true
!include FileFunc.nsh
; Decode files independently so upgrades can skip the bytes already on disk.
SetCompressor zlib
; Verify newly written files before use. Reopening an intact bundle does not read the whole EXE.
CRCCheck off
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
Var CheckedPreviousPayload
Var FileInfo
Var HashProvider
Var HashBuffer
Var BootstrapDir

!macro PayloadFile index name directory length digest reusePrevious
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
  StrCmp $OutputDirectory "${directory}" payload_write_${index}
  ClearErrors
  SetOutPath "$INSTDIR\${directory}"
  IfErrors extractFailed
  StrCpy $OutputDirectory "${directory}"
payload_write_${index}:
  !if ${reusePrevious} = 1
    StrCpy $0 "${name}"
    StrCpy $1 "${length}"
    StrCpy $2 "${digest}"
    Call CopyPreviousFile
    Pop $0
    StrCmp $0 0 0 payload_done_${index}
  !endif
  ClearErrors
  File "${DL_STAGE}\${name}"
  IfErrors extractFailed
  StrCpy $0 "$INSTDIR\${name}"
  StrCpy $1 "${length}"
  StrCpy $2 "${digest}"
  StrCpy $3 0
  Call PayloadMatches
  Pop $0
  StrCmp $0 1 payload_done_${index}
  Delete "$INSTDIR\${name}"
  Goto extractFailed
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
  System::Call 'kernel32::SetEnvironmentVariableW(w "DL_PORTABLE_APP_DIR", w "$INSTDIR") i'
  System::Call 'kernel32::SetEnvironmentVariableW(w "DL_PORTABLE_BOOTSTRAP_DIR", p 0) i'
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

; Called only for background components. $0 is the relative name, $1 the length, $2 its SHA-256.
Function CopyPreviousFile
  StrCmp $CheckedPreviousPayload 1 checked
  Call FindPreviousPayload
  StrCpy $CheckedPreviousPayload 1
checked:
  StrCmp $PreviousPayload "" skip
  Push $0
  StrCpy $0 "$PreviousPayload\$0"
  StrCpy $3 0
  Call PayloadMatches
  Pop $9
  Pop $0
  StrCmp $9 1 0 skip
  System::Call 'kernel32::CopyFileW(w "$PreviousPayload\$0", w "$INSTDIR\$0", i 0) i.r9'
  Push $9
  Return
skip:
  Push 0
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
  Delete "$INSTDIR\payload.ready"
  IfFileExists "$INSTDIR\payload.ready" failed
  StrCpy $Preparing 1
  Return
failed:
  Call PrepareFailed
FunctionEnd

Function LaunchConsole
  ; 重复打开时交给已经运行的实例，避免出现另一个主窗口。
  IfFileExists "$AppHome\application.lock" probe open
probe:
  System::Call 'kernel32::CreateFileW(w "$AppHome\application.lock", i 0xc0000000, i 7, p 0, i 3, i 0x80, p 0) p.r0'
  StrCmp $0 -1 done
  System::Call 'kernel32::LockFile(p r0, i 0, i 0, i 1, i 0) i.r1'
  StrCmp $1 0 busy
  System::Call 'kernel32::UnlockFile(p r0, i 0, i 0, i 1, i 0) i'
  System::Call 'kernel32::CloseHandle(p r0) i'
open:
  System::Call 'kernel32::GetCurrentProcessId() i.r0'
  System::Call 'kernel32::GetTickCount64() l.r1'
  StrCpy $BootstrapDir "$INSTDIR\console-$0-$1"
  ClearErrors
  CreateDirectory "$BootstrapDir"
  IfErrors fallback
  System::Call 'kernel32::SetEnvironmentVariableW(w "DL_PORTABLE_BOOTSTRAP_DIR", w "$BootstrapDir") i.r0'
  StrCmp $0 0 fallback
  System::Call 'kernel32::SetEnvironmentVariableW(w "DL_DESKTOP_SURFACE", w "console") i'
  SetOutPath "$INSTDIR\desktop"
  StrCpy $OutputDirectory ""
  Call StartConsoleProcess
  Pop $6
  System::Call 'kernel32::SetEnvironmentVariableW(w "DL_DESKTOP_SURFACE", p 0) i'
  StrCmp $6 0 fallback
  ClearErrors
  FileOpen $0 "$BootstrapDir\window.pid" w
  IfErrors fallback
  FileWrite $0 "$6"
  FileClose $0
  IfErrors fallback
  ; Give the renderer a head start. A slow first paint keeps the same running process.
  StrCpy $0 0
wait:
  IfFileExists "$BootstrapDir\window-started.json" done
  IfFileExists "$BootstrapDir\cancel" fallback
  IntCmp $0 30 done 0 done
  Sleep 100
  IntOp $0 $0 + 1
  Goto wait
fallback:
  ClearErrors
  FileOpen $0 "$BootstrapDir\stop" w
  IfErrors clear
  FileClose $0
clear:
  System::Call 'kernel32::SetEnvironmentVariableW(w "DL_PORTABLE_BOOTSTRAP_DIR", p 0) i'
  System::Call 'kernel32::SetEnvironmentVariableW(w "DL_DESKTOP_SURFACE", p 0) i'
  StrCpy $BootstrapDir ""
  Goto done
busy:
  System::Call 'kernel32::CloseHandle(p r0) i'
done:
  ClearErrors
FunctionEnd

Function StartConsoleProcess
  ; The Unicode NSIS stub is x86: STARTUPINFOW is 68 bytes and PROCESS_INFORMATION is 16 bytes.
  StrCpy $6 0
  System::Call 'kernel32::GlobalAlloc(i 0x40, p 68) p.r1'
  StrCmp $1 0 done
  System::Call 'kernel32::GlobalAlloc(i 0x40, p 16) p.r2'
  StrCmp $2 0 freeStartup
  System::Call '*$1(i 68)'
  StrCpy $0 '"$INSTDIR\desktop\Makotsu.exe"'
  System::Call 'kernel32::CreateProcessW(w "$INSTDIR\desktop\Makotsu.exe", w r0, p 0, p 0, i 0, i 0, p 0, w "$INSTDIR\desktop", p r1, p r2) i.r3'
  StrCmp $3 0 freeProcess
  System::Call '*$2(p .r4, p .r5, i .r6, i)'
  System::Call 'kernel32::CloseHandle(p r4) i'
  System::Call 'kernel32::CloseHandle(p r5) i'
freeProcess:
  System::Call 'kernel32::GlobalFree(p r2) p'
freeStartup:
  System::Call 'kernel32::GlobalFree(p r1) p'
done:
  Push $6
FunctionEnd

Function OpenDatabaseStage
  StrCmp $BootstrapDir "" done
  ClearErrors
  FileOpen $0 "$BootstrapDir\database-files" w
  IfErrors done
  FileClose $0
done:
  ClearErrors
FunctionEnd

Function StartCore
  StrCmp $BootstrapDir "" done
  IfFileExists "$BootstrapDir\cancel" done
  ClearErrors
  FileOpen $0 "$BootstrapDir\core-files" w
  IfErrors failed
  FileClose $0
  Call LaunchBackend
done:
  Return
failed:
  Call PrepareFailed
FunctionEnd

Function LaunchBackend
  SetOutPath "$INSTDIR"
  StrCpy $OutputDirectory ""
  ClearErrors
  Exec '"$INSTDIR\runtime\python\pythonw.exe" "$INSTDIR\portable_windows.py"'
  IfErrors failed
  Return
failed:
  Call PrepareFailed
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
  StrCmp $UnpackLock "" +2
  System::Call 'kernel32::CloseHandle(p $UnpackLock) i'
  StrCmp $BootstrapDir "" errorDialog
  ClearErrors
  FileOpen $0 "$BootstrapDir\unpack.failed" w
  IfErrors errorDialog
  FileClose $0
  Goto failed
errorDialog:
  MessageBox MB_OK|MB_ICONSTOP "无法在 EXE 所在目录准备运行文件。请确认该文件夹可写且有足够空间。$\r$\n$AppHome"
failed:
  SetErrorLevel 1
  Quit
FunctionEnd

Section
  ; Allocate WIN32_FILE_ATTRIBUTE_DATA once and inspect file metadata without opening each file.
  System::Alloc 36
  Pop $FileInfo
  StrCmp $FileInfo 0 extractFailed
  Call ReadMarker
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
  StrCmp $BootstrapDir "" direct
  ClearErrors
  FileOpen $0 "$BootstrapDir\presentation.ready" w
  IfErrors extractFailed
  FileClose $0
  Goto complete
direct:
  Call LaunchBackend
complete:
  System::Call 'kernel32::CloseHandle(p $UnpackLock) i'
  Goto done

extractFailed:
  Delete "$INSTDIR\payload.ready"
  Call PrepareFailed
done:
SectionEnd
