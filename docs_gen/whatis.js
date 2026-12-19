// "RRXP Communicator what is.docx" (Nederlands)
// node whatis.js [versie] [datum] [uitvoer.docx]
const fs = require('fs');
const { Document, Packer, Paragraph, TextRun, PageBreak } = require('docx');
const L = require('./lib');
// Version and date default to rrxp_version.py, so the documents always carry the current release.
const PV = (() => { try { const t = fs.readFileSync(require('path').join(__dirname, '..', 'rrxp_version.py'), 'utf8');
  return { v: (t.match(/__version__\s*=\s*"([^"]+)"/) || [])[1], d: (t.match(/VERSION_DATE\s*=\s*"([^"]+)"/) || [])[1] }; } catch (e) { return {}; } })();
const VER = process.argv[2] || PV.v || "?";
const DATE = process.argv[3] || PV.d || "";
const OUT = process.argv[4] || "RRXP Communicator what is.docx";
const c = [];

c.push(new Paragraph({ style: "Title", children: [new TextRun("RRXP Communicator")] }));
c.push(new Paragraph({ spacing: { after: 180 }, children: [new TextRun({ text: `Wat is het en hoe gebruik je release ${VER}?`, size: 28, color: "404040" })] }));
c.push(...L.note(`Release ${VER}`, `Bijgewerkt ${DATE}. Dit document beschrijft release ${VER}. Alle wijzigingen per release staan in CHANGELOG.txt en RELEASE_NOTES_${VER}.md; hoofdstuk 2 toont het belangrijkste sinds 1.2.3.`));
c.push(L.p("**Platform:** Windows 10 / Windows 11 (64-bit). De kant-en-klare EXE's hebben geen Python nodig."));
c.push(new Paragraph({ children: [new PageBreak()] }));

c.push(L.h1("1. Wat is RRXP Communicator?"));
c.push(L.p("RRXP Communicator is de centrale brug tussen een transceiver, een ELAD TMate2, SDR-webpagina's en radioprogramma's. Een rig-backend is eigenaar van de radioverbinding; alle andere clients delen dezelfde frequentie, mode en VFO-status. Daardoor strijden programma's niet om dezelfde COM-poort."));
c.push(...L.table(["Onderdeel", "Functie"], [
  ["Rig-backends", "OmniRig, Ham Radio Deluxe, Hamlib rigctld, Kenwood/Yaesu CAT, Icom CI-V via COM en IC-7300 MK2 via LAN (`backend = icomtcp`)."],
  ["SDR", "Tweerichtingssynchronisatie met WebSDR, KiwiSDR, Web-888, OpenWebRX en UberSDR via ingebouwde browser of Tampermonkey."],
  ["Bediening", "TMate2, dashboard, beide VFO's, zend-VFO-markering, mode-matrix en afzonderlijke audio-uitgang voor 2e-VFO-vensters."],
  ["Programma's", "WSJT-X/JTDX/fldigi via rigctld, minstens 25 RRXP-webgebruikers via CAT WebSocket, DX-spots en N1MM+ RadioInfo via UDP."],
], [2500, 6526]));

c.push(L.h1("2. Nieuw sinds release 1.2.3"));
c.push(...L.table(["Release", "Belangrijkste nieuwigheden"], [
  ["1.3.0", "Tweede VFO via rigctl / CAT (f VFOB, F VFOB <hz>)."],
  ["1.4.0 - 1.4.2", "QSO's loggen zoals WSJT-X: POST /wsjtx-log op de CAT-poort (WSJT-X- of N1MM-formaat, QTH-veld)."],
  ["1.4.3", "WinKeyer voor de RRXPV2-pagina in de ingebouwde browser zonder COM-poortvraag ([winkeyer] port)."],
  ["1.4.4 - 1.4.18", "Dashboard: RX/TX-VFO-markering, snelknoppen, RTTY/PKT-modeknoppen; updates in de app; OmniRig-mode- en RX-VFO-fixes; browserscript 6.x."],
  ["1.4.19", "Icom RC-28 afstemknop (USB, geen driver)."],
  ["1.4.20 - 1.4.22", "Ingebouwde browser: zoomen (Ctrl + / - / 0) en harde refresh (Ctrl+F5); modewissels van RRXP-pagina's bereiken altijd de rig."],
  ["1.4.23 - 1.4.26", "Standaardbladwijzers K9AY en Beverages; de engine start automatisch na het opstarten ([gui] autostart)."],
  ["1.4.27", "Rotor voor de K9AY- / Beverages-pagina's: Hamlib rotctld (TCP 4533) of PstRotator (UDP 12000) kiest de dichtstbijzijnde ontvangstrichting."],
  ["1.4.28", "Dashboard toont alle actieve services en de actieve RRXP-ontvangstrichting per pagina."],
], [2000, 7026]));
c.push(L.h2("2.1 Release 1.2.3: meerdere CAT-gebruikers"));
c.push(...L.table(["Onderwerp", "Wat is toegevoegd of opgelost"], [
  ["Minstens 25 gebruikers", "De gegarandeerde ondergrens is 25 gelijktijdige CAT-gebruikers; standaard zijn 32 slots beschikbaar."],
  ["Verbindingspiek", "De TCP-wachtrij is verhoogd naar 128 zodat veel browsers na een herstart tegelijk kunnen verbinden."],
  ["Centrale server", "De bind address staat in de GUI. De frontend accepteert een centrale ws/wss-URL via globale instelling, queryparameter of local storage."],
  ["CAT-protocol", "Vaste endpoint `/proxy`, subprotocol `rrxp-cat-v1`, uitgebreide rigctl-antwoorden, controle van pad en Origin en verplichte gemaskeerde browserframes."],
  ["Betrouwbaarheid", "`cat_worker.js` herverbindt met begrensde back-off, bewaart wachtende schrijfopdrachten en begrenst de wachtrijen."],
  ["Diagnose", "`/cat/status` toont aantal clients, minimumcapaciteit 25, maximumcapaciteit, backlog en bezette slots."],
  ["IC-7300 MK2 LAN", "De aangeleverde `icomtcp.py`-functionaliteit is in de engine geïntegreerd. Login, sessietoken, keepalive, CI-V-frequentie/mode en VFO B werken via het LAN."],
  ["KiwiSDR CW-fix", "Wanneer `[sdr] cw_offset = no`, wordt een recente browser-echo met de oude 500 Hz of ingestelde CW-pitch niet meer als echte afstemming terug naar de radio geschreven."],
  ["N1MM+", "RRXP ontvangt `RadioInfo` XML op UDP 12060. Frequentie, mode, radiofocus en split/TX-frequentie kunnen de gedeelde RRXP-status en de rig volgen."],
  ["Veiligheid", "N1MM bindt standaard alleen aan 127.0.0.1 en accepteert standaard alleen de lokale afzender. Wachtwoorden worden door `--show-config` gemaskeerd."],
  ["Release", "Een bursttest met 32 clients en 500 pollcycli over 25 gelijktijdige gebruikers is toegevoegd."],
], [2350, 6676]));
c.push(L.p("Release 1.2.3 behoudt het `/proxy`-protocol van 1.2.2. Bestaande waarden onder 25 worden automatisch naar 25 verhoogd; de nieuwe standaard is 32."));

c.push(L.h2("2.2 CAT instellen voor minstens 25 gebruikers"));
c.push(...L.code([
  "[wsrigctl]", "enabled = yes", "host = 0.0.0.0", "port = 4531",
  "max_clients = 32", "allowed_origins = https://receiver.example", "log_traffic = no",
]));
c.push(...L.table(["Onderdeel", "Waarde"], [
  ["WebSocket", "Lokaal `ws://127.0.0.1:4531/proxy`; centraal via serveradres of WSS reverse proxy."],
  ["Status", "`http://127.0.0.1:4531/cat/status`; gebruikt geen CAT-slot."],
  ["Capaciteit", "Minimum 25, standaard 32 en instelbaar tot 256; `/spots` telt niet mee."],
  ["Frontend-URL", "`window.RRXP_CAT_WS_URL`, `?catws=wss://.../proxy` of local storage `rrxp_cat_ws_url`."],
  ["Beveiliging", "Exacte Origin, beperkte firewall en bij HTTPS/internet een geauthenticeerde TLS reverse proxy."],
], [2500, 6526]));

c.push(L.h1("3. Installeren en starten"));
c.push(...L.steps([
  `Pak \`RRXP_communicator_${VER}.zip\` uit naar een tijdelijke map.`,
  "Start `install.bat` en daarna `install_gui.bat`. Een bestaande `rrxp_communicator.ini` blijft behouden; nieuwe standaarden verschijnen als `.new`.",
  "Start **RRXP communicator GUI**, open **Settings** en kies de rig-backend. Zet TMate2 uit wanneer die niet aanwezig is.",
  "Klik **Save & restart engine** en controleer de Log op de versie, de backend en de geopende services.",
]));
c.push(...L.note("Volledig versus deelbaar pakket", "Het volledige pakket bevat de aangeleverde lokale IC-7300 MK2-instellingen. Het share-safe pakket bevat geen wachtwoord of privé-IP en heeft N1MM standaard uit."));

c.push(L.h1("4. IC-7300 MK2 via LAN"));
c.push(L.p("Kies `backend = icomtcp`. De historische backendnaam bevat 'tcp', maar de geïntegreerde radiosessie gebruikt UDP-framing rond standaard CI-V-berichten. De bediening is CAT/control-only; audio blijft via de SDR/browserroute lopen."));
c.push(...L.code([
  "[rig]",
  "backend = icomtcp",
  "icomtcp_host = 192.0.2.10       # vervang door het radio-adres",
  "icomtcp_port = 50001",
  "icomtcp_user = <radio-gebruiker>",
  "icomtcp_password = <radio-wachtwoord>",
  "icomtcp_timeout = 3.0",
  "icomtcp_heartbeat = 0.5",
  "icomtcp_local_ip =",
  "civ_address = 0x94",
  "civ_controller = 0xE0",
  "civ_cmd25 = yes",
]));
c.push(...L.bullets([
  "Gebruikersnaam en wachtwoord zijn maximaal 16 UTF-8-bytes in het gebruikte Icom-loginframe.",
  "`civ_address` moet overeenkomen met de radio. Controleer dit in het CI-V-menu.",
  "`civ_cmd25 = yes` laat RRXP de tweede VFO lezen en schrijven op ondersteunde Icom-radio's.",
  "Controleer met `--show-config`; het wachtwoord wordt als `***` weergegeven.",
]));

c.push(L.h1("5. KiwiSDR CW-synchronisatiefix"));
c.push(L.p("Bij CW kan een SDR de getoonde passbandfrequentie terugsturen in plaats van de draaggolffrequentie. Oudere KiwiSDR/Web-888-clients gebruikten vaak 500 Hz verschil. Als RRXP die echo opnieuw naar de rig stuurde, ontstond een afstemlus."));
c.push(...L.code([
  "[sdr]",
  "cw_pitch = 650",
  "cw_offset = no",
]));
c.push(...L.table(["Situatie", "Gedrag in 1.2.0"], [
  ["Recente CW-echo op -500 Hz", "Genegeerd als verouderde browserfeedback (1.2.0-fix)."],
  ["Recente CW-echo op de ingestelde pitch", "Genegeerd als verouderde browserfeedback."],
  ["Andere afstemming, niet-CW of een oudere aanvraag", "Wordt normaal verwerkt."],
  ["`cw_offset = yes`", "Bestaande toonoffsetconversie blijft actief."],
], [3300, 5726]));

c.push(L.h1("6. N1MM+ via UDP 12060"));
c.push(L.p("N1MM Logger+ verstuurt `RadioInfo` XML bij frequentie- of modewijzigingen en periodiek. RRXP converteert de N1MM-frequentie-eenheden van 10 Hz naar Hz en kan frequentie, mode en splitstatus toepassen."));
c.push(L.h2("6.1 N1MM+ instellen"));
c.push(...L.steps([
  "Open in N1MM+: **Config > Configure Ports > Broadcast Data**.",
  "Vink **Radio** aan.",
  "Stel de bestemming in op `127.0.0.1:12060` wanneer beide programma's op dezelfde pc draaien.",
  "Start of herstart de RRXP-engine en controleer `N1MM+ RadioInfo UDP on 127.0.0.1:12060` in de Log.",
]));
c.push(L.h2("6.2 RRXP-configuratie"));
c.push(...L.code([
  "[n1mm]",
  "enabled = yes",
  "host = 127.0.0.1",
  "port = 12060",
  "radio_nr = 0",
  "control_frequency = yes",
  "control_mode = yes",
  "track_split = yes",
  "track_tx = no",
  "allowed_senders = 127.0.0.1",
  "log_packets = no",
]));
c.push(...L.table(["Instelling", "Betekenis"], [
  ["radio_nr", "0 volgt de N1MM-ontvangstfocus; 1 of 2 kiest een vaste N1MM-radio."],
  ["control_frequency / control_mode", "Schrijft de ontvangen frequentie/mode via de gewone RRXP-rigworker."],
  ["track_split", "Gebruikt `IsSplit` en de betrouwbare `TXFreq` uit het actieve SO2V/SO2R-pakket voor tweede VFO en TX-markering."],
  ["track_tx", "Standaard uit: N1MM ziet geen PTT of CW-paddle die buiten N1MM wordt gestart."],
  ["allowed_senders", "Spatiegescheiden IP-allowlist. Leeg betekent iedere afzender."],
], [2900, 6126]));
c.push(...L.note("N1MM op een andere pc", "Gebruik alleen dan `host = 0.0.0.0` en vul het IP-adres van de N1MM-pc expliciet in bij `allowed_senders`. Open UDP 12060 alleen op het lokale netwerk."));

c.push(L.h1("7. Belangrijkste poorten"));
c.push(...L.table(["Poort", "Protocol", "Functie"], [
  ["4531", "TCP", "CAT WebSocket `/proxy`, `/cat/status` en DX-spots"],
  ["4532", "TCP", "Hamlib rigctld-server voor WSJT-X/JTDX/fldigi"],
  ["8765", "TCP", "Browserscript-API en `/install`"],
  ["12060", "UDP", "N1MM+ RadioInfo XML (optioneel, standaard localhost)"],
  ["50001", "UDP", "Icom LAN-controlservice in de aangeleverde IC-7300 MK2-configuratie"],
  ["7809", "TCP", "Uitgaand naar Ham Radio Deluxe"],
  ["7373", "TCP", "Uitgaand naar de DX-cluster"],
], [1300, 1500, 6226]));

c.push(L.h1("8. Probleemoplossing"));
c.push(...L.table(["Probleem", "Controle"], [
  ["IC-7300 MK2: geen loginreply", "Radio-IP, UDP-poort 50001, gebruiker/wachtwoord, LAN-instellingen en lokale firewall controleren."],
  ["IC-7300 MK2: geen frequentie", "CI-V-adres/controller controleren en `civ_cmd25` testen."],
  ["KiwiSDR blijft 500 Hz springen", "`[sdr] cw_offset = no`, actuele browsercode en slechts één synchronisatiescript gebruiken."],
  ["N1MM doet niets", "Radio-broadcast aan? Bestemming 127.0.0.1:12060? `[n1mm] enabled = yes`? Afzender toegestaan?"],
  ["Verkeerde N1MM-radio", "`radio_nr = 0` volgt de groene ontvangstfocus; kies 1 of 2 voor een vaste radio."],
  ["N1MM TX-indicatie mist hand-PTT", "Verwacht: `IsTransmitting` geldt alleen voor uitzendingen die N1MM zelf start. Laat `track_tx = no`."],
  ["CAT maakt geen verbinding", "Poort 4531, pad `/proxy`, toegestane Origin en `/cat/status` controleren."],
  ["Externe gebruiker verbindt niet", "Bind address, firewall, Origin en `catws`-URL controleren."],
  ["33e gebruiker blijft herverbinden", "Verwacht bij de standaard 32 slots. Verhoog `max_clients` alleen na capaciteitstest van de host."],
  ["Welke versie draait?", `Linksboven in de GUI, eerste logregel of \`--version\`; dit document hoort bij release ${VER}.`],
], [3000, 6026]));

c.push(L.h1("9. Historiek en ondersteuning"));
c.push(L.p("Release 1.2.2 maakte de CAT-WebSocket expliciet en begrensd. Release 1.2.3 verhoogt de gegarandeerde capaciteit naar minstens 25 gebruikers, standaard 32, en voegt centrale ws/wss-configuratie en belastingsproeven toe."));
c.push(L.p("Voeg bij een supportvraag toe: versie, INI zonder `[browser_auth]` en zonder radio-wachtwoord, een debuglog, `/cat/status` en een korte beschrijving van de rig- en frontendopstelling."));

const doc = new Document({
  creator: "RRXP", title: `RRXP Communicator ${VER} - Wat is het`,
  description: "Nederlandstalig overzicht van RRXP Communicator",
  styles: L.styles, numbering: L.numbering,
  sections: [{ properties: { page: L.page }, ...L.headerFooter(`RRXP Communicator ${VER}`, "Pagina"), children: c }],
});
Packer.toBuffer(doc).then(b => fs.writeFileSync(OUT, b));
