RRXP communicator 1.4.33-win7.1 - Windows 7 editie
=================================================
Gestripte build van RRXP communicator 1.4.33 die draait op Windows 7 SP1
(32- en 64-bit). Dezelfde engine en dezelfde INI als de gewone versie;
alleen wat op Windows 7 niet werkt is aangepast of afgeschermd.

WAAROM WERKT DE GEWONE VERSIE NIET OP WINDOWS 7?
  * de EXE's zijn gebouwd met Python 3.13 64-bit; Python 3.9+ draait niet op
    Windows 7 (3.8.10 is de laatste)
  * de code gebruikt dataclass(slots=True) (Python 3.10+) en
    argparse.BooleanOptionalAction (Python 3.9+): onder Python 3.8 crasht het
    programma al bij de start
  * PyInstaller 6 maakt EXE's die op Windows 7 niet meer starten
  * de GUI gebruikt Edge WebView2; Windows 7 heeft dat niet standaard
  * install.bat gebruikt PowerShell 3+/Windows 8+ commando's (Unblock-File,
    New-NetFirewallRule, $PSScriptRoot); Windows 7 heeft PowerShell 2.0

WAT IS ER ANDERS IN DEZE EDITIE
  * broncode compatibel met Python 3.8 (slots weg uit DXSpot, eigen
    --optie/--no-optie backport). Gedrag, INI, poorten en protocol identiek.
  * gebouwd met Python 3.8.10 32-bit + PyInstaller 5.13.2 (vaste versies in
    requirements-win7.txt) -> een 32-bit EXE draait op 32- en 64-bit Win7
  * GUI: eigen reserve-koppeling (HTTP, met token) als de pywebview-koppeling
    op WebView2 109 niet opstart; "HTTP bridge" staat dan naast de versie
  * GUI controleert bij de start of WebView2 aanwezig is en toont anders een
    duidelijke melding (in plaats van een kapot venster)
  * nieuwe installer install_win7.bat: puur batch + VBScript, geen PowerShell
  * versie <versie>-win7.1 (bestandseigenschappen <versie>.7)

WAT BLIJFT WERKEN (getest onder Python 3.8)
  alle rig-backends (omnirig, hrd, hrdip, kenwood, yaesu, icom, icomtcp,
  rigctld, opslog), TMate2, HTTP 8765 + userscript /install, rigctld 4532,
  CAT WebSocket /proxy + /cat/status + /spots op 4531 (25-256 gebruikers),
  N1MM+ UDP 12060, DX-cluster, [modemap], alle command-line opties.

WAT VALT WEG / BEPERKINGEN
  * rrxp_gui.exe werkt alleen met Microsoft Edge WebView2 Runtime 109
    (de laatste versie die nog op Windows 7 installeert). Zonder WebView2:
    gebruik rrxp_communicator.exe (zelfde engine, log in een consolevenster).
    De ingebouwde browser van de GUI is dan Chromium 109; zeer nieuwe
    SDR-webpagina's kunnen daarin minder goed werken.
  * Browser voor het userscript op Windows 7: Firefox 115 ESR of Supermium
    met Tampermonkey. Moderne Chrome/Edge draaien niet meer op Windows 7.
  * Windows 7 krijgt geen beveiligingsupdates meer: laat poort 4531 / 8765 op
    127.0.0.1 (standaard) of alleen op een vertrouwd LAN.

VEREISTEN OP DE WINDOWS 7 PC
  * Windows 7 SP1 met updates KB2533623 en KB2999226 (Universal C Runtime).
    Zonder deze updates start de EXE niet ("api-ms-win-crt..." / DLL-fout).
  * OmniRig-backend: OmniRig zelf geinstalleerd (zoals altijd)
  * GUI: .NET Framework 4.8 en WebView2 Runtime 109 (x86 of x64)

INSTALLEREN OP DE WINDOWS 7 PC
  1. Pak RRXP_communicator_<versie>-win7.1.zip uit
  2. install_win7.bat                    -> %LOCALAPPDATA%\RRXP_communicator
     install_win7.bat D:\RRXP            ander pad
     install_win7.bat D:\RRXP firewall   (als administrator, alleen voor LAN)
     install_win7.bat uninstall
  3. Start "RRXP communicator" (console) of "RRXP communicator GUI"
  4. Userscript: open http://127.0.0.1:8765/install in Firefox/Supermium
  Een bestaande rrxp_communicator.ini wordt nooit overschreven.
  Bouwen kan ook op de Windows 7 PC zelf (PowerShell 2.0 wordt ondersteund).

BOUWEN (op je gewone Windows 10/11 PC, in deze map win7\)
  1. Installeer Python 3.8.10 32-bit naast je huidige Python:
     https://www.python.org/downloads/release/python-3810/
     -> "Windows installer (32-bit)", vink "py launcher" aan
  2. build_win7.bat           (of: build_win7.bat -Clean / -NoGui / -NoZip)
     maakt .venv38, installeert requirements-win7.txt, draait de tests,
     bouwt dist\rrxp_communicator.exe en dist\rrxp_gui.exe en
     release\RRXP_communicator_<versie>-win7.1\ + .zip
  De originele bestanden in de map erboven worden niet aangeraakt.
