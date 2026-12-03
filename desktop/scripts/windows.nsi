Unicode true
!include "MUI2.nsh"
!include "x64.nsh"
!define APPKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\dbchat"
!define MUI_ICON "..\assets\icon.ico"
!define MUI_UNICON "..\assets\icon.ico"
Name "dbchat"
OutFile "..\release\dbchat-${VERSION}-windows-x64-setup.exe"
InstallDir "$LOCALAPPDATA\Programs\dbchat"
RequestExecutionLevel user
SetCompressor /SOLID zlib
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "SimpChinese"

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_OK "需要 64 位 Windows。"
    Abort
  ${EndIf}
FunctionEnd

Section
  SetOutPath "$INSTDIR"
  File /r "..\release\win-unpacked\*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  CreateShortcut "$SMPROGRAMS\dbchat.lnk" "$INSTDIR\dbchat.exe"
  CreateShortcut "$DESKTOP\dbchat.lnk" "$INSTDIR\dbchat.exe"
  WriteRegStr HKCU "${APPKEY}" "DisplayName" "dbchat"
  WriteRegStr HKCU "${APPKEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${APPKEY}" "DisplayIcon" "$INSTDIR\dbchat.exe"
  WriteRegStr HKCU "${APPKEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
SectionEnd

Section "Uninstall"
  Delete "$SMPROGRAMS\dbchat.lnk"
  Delete "$DESKTOP\dbchat.lnk"
  DeleteRegKey HKCU "${APPKEY}"
  !include "..\release\remove-files.nsh"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
SectionEnd
