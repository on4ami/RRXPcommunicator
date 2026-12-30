# RRXP Communicator – v1.4.41

Huidige versie: **1.4.41** (Windows 7-editie 1.4.41-win7.1). Alle wijzigingen per versie staan in `CHANGELOG.txt`
en `RELEASE_NOTES_<versie>.md`; de handleiding voor de GUI is `README_GUI.txt`.

## Nieuw in 1.4.41
- **Thema's zoals RRXPv2**: onder **Settings > Appearance** kies je Classic, RRXPv2 dark of RRXPv2 light. Kleuren, knoppen
  en de menubalk bovenaan zijn zoals op de RRXPv2-pagina's. Het thema geldt direct, zonder herstart.

## Nieuw in 1.4.40
- **Terug naar het Dashboard na opslaan**: **Save & restart engine** sluit Settings en opent het Dashboard, waar je de
  engine ziet herstarten. **Save settings** (zonder herstart) blijft in Settings.

## Nieuw in 1.4.39
- **Quick open in de externe browser**: op het Dashboard opent Ctrl + linksklik de link in de externe browser op VFO A
  en Ctrl + rechtsklik op VFO B. De rig volgen werkt daar via het sync-script in Tampermonkey.

## Nieuw in 1.4.38
- **Antenne per band via OmniRig** (Settings > Antenna per band, standaard uit): een tabel met per band de
  antenne-ingang van een Yaesu voor VFO A en VFO B, bijvoorbeeld antenne 4 op 60 m en 6 m en antenne 1 op alle andere
  banden. Wordt gezet bij elke bandwissel, nooit tijdens TX. Een met de hand gekozen antenne blijft tot de volgende
  bandwissel; een met de hand ingeschakelde RX-antenne blijft aan. `ANT n + RX` schakelt de RX-antenne per band in.
- **Antenne op het Dashboard**: de gebruikte antenne van VFO A en B zoals de rig ze meldt, met een knop **RX ANT** om de
  RX-antenne in of uit te schakelen. Werkt ook als de automatische antennekeuze uit staat.

## Nieuw in 1.4.37
- **Zoomen met de muis in de interne browser is nu Ctrl+Shift+muiswiel.** Ctrl+muiswiel alleen zoomt niet meer
  (het scrollt gewoon). Ctrl +, Ctrl - en Ctrl 0 blijven werken, en het zoomniveau wordt nog steeds per site onthouden.

## Nieuw in 1.4.36
- **SDR-frequentie vasthouden tijdens TX werkt nu ook op een drukke CAT-lijn**: de TX-status wordt bij Yaesu-rigs via
  OmniRig rechtstreeks aan de rig gevraagd, en een "Fake It"-sprong (500, 1000 of 1500 Hz in een DATA-mode) wordt ook
  zonder TX-status herkend. Zo'n sprong met de afstemknop volgen de SDR-pagina's pas na 15 s.

## Nieuw in 1.4.35
- **KiwiSDR actief houden** (`[sdr] keep_alive = yes`, Settings > SDR / CW, standaard uit): KiwiSDR- en Web-888-pagina's
  verbreken niet meer wegens inactiviteit, zolang de pagina open is en de engine draait. Daglimieten van de eigenaar
  blijven gelden.

## Nieuw in 1.4.34
- **SDR-frequentie vasthouden tijdens TX** (`[rig] sdr_hold_on_tx = yes`, Settings > Rig connection, standaard uit):
  zet een FT8-programma de rig tijdens het zenden tijdelijk op een andere frequentie (split "Fake It"), dan blijven de
  SDR- en RRXP-pagina's op de ontvangstfrequentie. In DATA-modes volgen ze de rig 1,5 s later. Niet met de HRD-backends.

## Nieuw in 1.4.33
- **Remote SDR volgt frequentie en mode van de rig**: een SDR-pagina (KiwiSDR, Web-888, WebSDR, OpenWebRX, UberSDR)
  wordt eerst op de frequentie én de mode van de rig gezet; pas daarna kan ze de rig aansturen. DIGI-U / PKT-U en
  RTTY-U worden USB, DIGI-L / PKT-L en RTTY-L worden LSB. In het venster voor de 2e VFO kwam een KiwiSDR bij een rig
  in digimode in AM te staan.

## Nieuw in 1.4.32
- **Samenwerken met OpsLog** (`[rig] backend = opslog`, Settings > Rig connection > Backend): OpsLog houdt de radio
  vast, de Communicator leest en zet frequentie, mode en split via OpsLog (tweerichting). In OpsLog: Settings > CAT >
  Share CAT, protocol **Hamlib NET rigctl**, poort **4534**. Zonder die koppeling kan de Communicator OpsLog enkel
  volgen via UDP 12060 (outbound **N1MM RadioInfo (freq + mode)**).

## Nieuw in 1.4.31
- **Frequenties buiten het IARU-bandplan negeren** (`[rig] iaru_bandplan = off | 1 | 2 | 3 | all`, Settings > Rig connection):
  pagina's en programma's kunnen de rig dan niet meer buiten de amateurbanden van die IARU-regio zetten. Standaard uit.
  `all` neemt de drie regio's samen (40 m 7000-7300 kHz zoals in regio 2).
  Tot 50 kHz buiten de bandgrenzen blijft toegelaten (`iaru_margin_khz = 50`).

## Nieuw in 1.4.29
- **Eén installer**: `RRXP_communicator_Setup_1.4.29.exe` installeert GUI, consoleprogramma, documentatie en
  browserscript in `%LOCALAPPDATA%\RRXP_communicator` (geen administratorrechten nodig), met startmenu, optionele
  snelkoppeling op het bureaublad, WebView2 als die ontbreekt en optioneel een firewallregel. De zip met
  `install.bat` blijft beschikbaar.
- **Upgrade behoudt je instellingen**: een bestaande `rrxp_communicator.ini` wordt nooit overschreven; nieuwe
  secties en sleutels worden toegevoegd en `[wsrigctl] allowed_origins` krijgt de RRXP-adressen die ontbreken.
  Dit gebeurt in de setup en bij elke GUI-start (ook in de Windows 7-editie 1.4.29-win7.1).

## Nieuw in 1.4.27 en 1.4.28
- **Rotor voor K9AY / Beverages**: een logprogramma of rotorprogramma stuurt "RRXP communicator" als rotor via Hamlib
  rotctld (TCP 4533) of PstRotator (UDP 12000); de RRXP-pagina in de ingebouwde browser kiest de dichtstbijzijnde
  ontvangstrichting. Module `rrxp_rotator.py`, INI-sectie `[rotator]`.
- **Dashboard** toont alle actieve services (ook de rotor) en de actieve RRXP-ontvangstrichting per pagina.

Kopie van de Communicator-bronbestanden uit `D:\RRXPcommunicator` (de hoofdmap met build-scripts,
GUI, tests en documentatie). Wijzig de Communicator daar en zet deze map daarna gelijk.

Rig <-> RRXPV2 koppeling (rigctl via WebSocket `ws://127.0.0.1:4531`, rigctld TCP 4532, HTTP).

## Nieuw in 1.4.2
- `/wsjtx-log` stuurt ook de **QTH** van het tegenstation mee (ADIF en N1MM-XML); naam en locator gingen al mee.

## Nieuw in 1.4.1
- `/wsjtx-log` kan ook **N1MM-XML** (`<contactinfo>`) sturen: formaat `wsjtx` (standaard), `n1mm` of `both`, te kiezen
  in het profiel van de webapp. HRD Logbook poort 2333 ("UDP5/ADIF-XML") aanvaardt enkel N1MM-XML.

## Nieuw in 1.4.0
- **QSO loggen zoals WSJT-X**: `POST http://127.0.0.1:4531/wsjtx-log` (enkel origins uit `[wsrigctl] allowed_origins`).
  Het WinKeyer-paneel van de webapp (knop/toets **F12 Log**) stuurt het QSO; de Communicator zendt het als WSJT-X
  UDP-berichten type 5 (QSO Logged) en type 12 (Logged ADIF) naar het logboek. Host en poort (standaard
  127.0.0.1:2237) staan in het profiel van de webapp onder "Op deze pc". Module `rrxp_wsjtx_log.py`.

## Sinds 1.3.0
- **VFO B**: `f VFOB`, `F VFOB <hz>` (ook `Sub`); VFO A <-> kanaal 1, VFO B <-> kanaal 2 in de webapp.
- **Paswoord onthouden**: `GET/PUT/DELETE http://127.0.0.1:4531/credentials`, per origin, enkel voor origins in
  `[wsrigctl] allowed_origins`. Windows: versleuteld met DPAPI (`rrxp_credentials.py`), elders base64 + chmod 600.

## Bestanden
`rrxp_communicator.py` (engine), `rrxp_version.py`, `rrxp_credentials.py`, `rrxp_wsjtx_log.py`, `dxcluster_client.py`,
`tmate2_display.py`, `tmate2_display_driver.py`, `rc28_controller.py` (Icom RC-28), `rrxp_rotator.py` (rotor), `requirements.txt`, `rrxp_communicator.example.ini`,
`CHANGELOG.txt`, `RELEASE_NOTES_<versie>.md`. Installatie: `py -m pip install -r requirements.txt`.

## Configuratie
Voeg de URL van je RRXPV2-site (exact, zonder slash) toe aan het INI-bestand:

    [wsrigctl]
    allowed_origins = https://jouw-domein.example

## Webapp
`frontend/public/cat_worker.js` is de legacy `cat_worker.js` (AGPL, ON1BEJ), uitgebreid met VFO B.
Vink in de webapp "RRXP Communicator volgen" aan; "ook naar rig sturen" schrijft frequentie/mode terug.
