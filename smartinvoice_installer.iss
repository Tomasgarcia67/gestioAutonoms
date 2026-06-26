; ============================================================
;  smartinvoice_installer.iss  —  SmartInvoice v1.0
;
;  COM GENERAR L'INSTAL·LADOR:
;    1. Col·loca aquest fitxer a: C:\...\Projecte-Python\
;    2. Executa build.bat per generar dist\SmartInvoice\
;    3. Obre aquest fitxer amb Inno Setup 6 i prem F9
;
;  NO cal cap plugin addicional.
; ============================================================

#define AppName        "Synthétix SmartInvoice"
#define AppVersion     "1.1.0"
#define AppPublisher   "Synthétix Systems"
#define AppURL         "https://www.synthetix.systems"
#define AppExeName     "SmartInvoice.exe"
#define SourceDir      "dist\SmartInvoice"

[Setup]
AppId={{A3F2C1D4-8B7E-4F9A-B2C3-D4E5F6A7B8C9}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL={#AppURL}
AppSupportURL={#AppURL}
AppUpdatesURL={#AppURL}

DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}

OutputDir=installer_output
OutputBaseFilename=SmartInvoice_Setup_v{#AppVersion}

; Icona i logo Synthétix
SetupIconFile=assets\smartinvoice.ico
UninstallDisplayIcon={app}\assets\smartinvoice.ico

Compression=lzma2/ultra64
SolidCompression=yes

MinVersion=10.0
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64

WizardStyle=modern
ShowLanguageDialog=no
PrivilegesRequiredOverridesAllowed=dialog

; Llicència mostrada durant la instal·lació
LicenseFile=LICENSE.txt

[Languages]
Name: "catalan"; MessagesFile: "compiler:Languages\Catalan.isl"
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "Crear accés directe a l'Escriptori"; GroupDescription: "Icones addicionals:"; Flags: checkedonce
Name: "startmenu";   Description: "Crear accés directe al Menú d'Inici";  GroupDescription: "Icones addicionals:"; Flags: checkedonce
Name: "startup";     Description: "Iniciar SmartInvoice automàticament amb Windows"; GroupDescription: "Inici automàtic:"; Flags: unchecked

[Dirs]
; Crea les carpetes necessàries durant la instal·lació
Name: "{app}\assets"
Name: "{app}\storage"
Name: "{app}\storage\db"
Name: "{app}\storage\attachments"
Name: "{app}\storage\exports"
Name: "{app}\src\config"

[Files]
; Aplicació principal (generada per build.bat)
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

; Logo i icona de marca
Source: "assets\synthetix-logo.png"; DestDir: "{app}\assets"; Flags: ignoreversion
Source: "assets\smartinvoice.ico"; DestDir: "{app}\assets"; Flags: ignoreversion

; Llicència (també queda al directori d'instal·lació)
Source: "LICENSE.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppName}";               Filename: "{app}\{#AppExeName}"; IconFilename: "{app}\assets\smartinvoice.ico"; Comment: "Gestió automàtica de factures per trimestres"; Tasks: startmenu
Name: "{group}\Desinstal·lar {#AppName}"; Filename: "{uninstallexe}"; Tasks: startmenu
Name: "{autodesktop}\Synthétix SmartInvoice"; Filename: "{app}\{#AppExeName}"; IconFilename: "{app}\assets\smartinvoice.ico"; Tasks: desktopicon; Comment: "Synthétix — Gestió automàtica de factures"
Name: "{autostartup}\{#AppName}";          Filename: "{app}\{#AppExeName}"; Tasks: startup

[Run]
Filename: "{app}\{#AppExeName}"; Description: "Obrir SmartInvoice ara"; Flags: nowait postinstall skipifsilent shellexec

[UninstallDelete]
Type: filesandordirs; Name: "{app}\storage"
Type: filesandordirs; Name: "{app}\__pycache__"

[Code]

// ── Comprova si ja hi ha una versió instal·lada ───────────────────────────
function GetUninstallString(): String;
var
  sUnInstPath: String;
  sUnInstallString: String;
begin
  sUnInstPath := ExpandConstant('Software\Microsoft\Windows\CurrentVersion\Uninstall\{#emit SetupSetting("AppId")}_is1');
  sUnInstallString := '';
  if not RegQueryStringValue(HKLM, sUnInstPath, 'UninstallString', sUnInstallString) then
    RegQueryStringValue(HKCU, sUnInstPath, 'UninstallString', sUnInstallString);
  Result := sUnInstallString;
end;

function IsUpgrade(): Boolean;
begin
  Result := (GetUninstallString() <> '');
end;

// ── Desinstal·la la versió anterior automàticament ────────────────────────
function UninstallOldVersion(): Integer;
var
  sUnInstallString: String;
  iResultCode: Integer;
begin
  Result := 0;
  sUnInstallString := GetUninstallString();
  if sUnInstallString <> '' then begin
    sUnInstallString := RemoveQuotes(sUnInstallString);
    if Exec(sUnInstallString, '/SILENT /NORESTART /SUPPRESSMSGBOXES', '',
            SW_HIDE, ewWaitUntilTerminated, iResultCode) then
      Result := 3
    else
      Result := 2;
  end else
    Result := 1;
end;

// ── Comprova si Python 3 està instal·lat ──────────────────────────────────
function TrobaPython(): Boolean;
var
  ResultCode: Integer;
begin
  Result := Exec('py', '-3 --version', '', SW_HIDE, ewWaitUntilTerminated, ResultCode)
            and (ResultCode = 0);
end;

// ── Comprova si SmartInvoice ja s'està executant ──────────────────────────
function InitializeSetup(): Boolean;
var
  Resposta: Integer;
begin
  Result := True;

  // Bloquejar si l'app ja s'executa
  if CheckForMutexes('SmartInvoiceMutex') then
  begin
    MsgBox('SmartInvoice ja s''està executant.' + #13#10 +
           'Tanca l''aplicació i torna a intentar-ho.', mbError, MB_OK);
    Result := False;
    Exit;
  end;

  // Si hi ha versió anterior, preguntar si es vol actualitzar
  if IsUpgrade() then
  begin
    Resposta := MsgBox(
      'Ja tens SmartInvoice instal·lat.' + #13#10 + #13#10 +
      'Vols actualitzar a la versió {#AppVersion}?' + #13#10 +
      '(La versió anterior es desinstal·larà automàticament)',
      mbConfirmation, MB_YESNO);
    if Resposta = IDNO then begin
      Result := False;
      Exit;
    end;
    UninstallOldVersion();
  end;

  // L'executable inclou Python — no cal instal·lar-lo per separat
end;

// ── Instal·la les dependències Python després de copiar els fitxers ───────
procedure CurStepChanged(CurStep: TSetupStep);
begin
  { L'exe PyInstaller ja inclou totes les dependències — res a instal·lar }
end;

// ── Confirmació de desinstal·lació amb avís de dades ─────────────────────
function InitializeUninstall(): Boolean;
begin
  Result := MsgBox(
    'Estàs a punt de desinstal·lar SmartInvoice.' + #13#10 + #13#10 +
    'ATENCIÓ: La base de dades de proveïdors i la sessió' + #13#10 +
    'de correu guardades s''esborraran.' + #13#10 + #13#10 +
    'Vols continuar?',
    mbConfirmation, MB_YESNO) = IDYES;
end;
