# Wijzigingen

Elke versie krijgt hier een kopje `## [x.y.z]`. Bij een nieuwe versie op main
maakt GitHub automatisch een release met dit stuk als tekst; HACS en Home
Assistant tonen dat als release notes bij de update.

## [0.11.6]

### Verbeterd
- Assist spreekt bedragen uit zoals je ze zegt: *€0,99* wordt "99 cent", *€1,50* "1 euro 50" en
  *€2,00* "2 euro".

## [0.11.5]

### Verbeterd
- Assist: bij *Wat is er in de aanbieding?* worden je favorieten nu eerst en apart genoemd
  ("Van je favorieten zijn er 2 in de aanbieding …"), daarna de overige aanbiedingen.
- Assist spreekt *OP=OP* uit als "op is op" in plaats van letter voor letter.
- Een soortnaam zonder merk op je lijst, zoals *Radler*, vindt nu ook merkacties waar hij onder kan
  vallen, bijvoorbeeld *Alle 0.0 Grolsch, Amstel, Bavaria en Warsteiner – 2e gratis*. Zo'n actie staat
  er altijd bij als *Valt dit eronder?* en BonusScanner onthoudt je keuze.
- Boodschappenkaart: bij gelijke korting staat de actie met de laagste prijs bovenaan, en een specifieke
  actie gaat voor een algemene.

## [0.11.4]

### Nieuw
- Een bon die je al hebt bevestigd, kun je nu verwijderen. In de Favorieten-tab staat onder de
  bespaarteller *Verwerkte bonnen*, met per bon een knop *Verwijderen*. De bedragen van die bon gaan
  dan uit de bespaarteller: korting die alleen van de bon kwam verdwijnt, afgevinkte items krijgen
  hun oude bedrag (of schatting) terug, en de onthouden prijzen en *laatst betaald* bij je favorieten
  worden teruggezet. Wat je op je lijst hebt afgevinkt, blijft afgevinkt.
- Bij bonnen die je vóór deze versie bevestigde, is het oude bedrag niet bewaard. Daar rekent
  BonusScanner het bedrag opnieuw uit de actie uit, zoals bij afvinken, en blijven onthouden prijzen
  van lijstitems staan.

## [0.11.3]

### Nieuw
- Bonnetje scannen vinkt ook af: staat een product van de bon nog open op je boodschappenlijst, dan
  stelt BonusScanner voor het af te vinken. Na *Bevestigen* wordt het op de lijst als gehaald gemarkeerd,
  en had het een actie, dan telt die meteen mee in de bespaarteller met het bedrag van de bon.
- Prijzen van de bon worden onthouden. Elk gekoppeld lijstitem krijgt de prijs per stuk van de bon
  (die wordt voorgesteld als je het item later weer afvinkt), en bij je favorieten staat
  *laatst betaald €… bij … (bon dd-mm)*. Die prijs gebruikt de bespaarteller ook als schatting.

### Verbeterd
- De AI Task-keuze staat standaard op *Standaard van Home Assistant*: BonusScanner volgt de AI Task
  uit *Instellingen → Systeem → AI Task*, ook als je die later wijzigt, en wijkt alleen af als je zelf
  een andere kiest.

## [0.11.2]

### Opgelost
- Bonnetje scannen gaf de foutmelding *No entity_id provided and no preferred entity set* als er in
  Home Assistant geen standaard-AI Task was ingesteld. BonusScanner kiest nu zelf een AI Task die
  foto's kan lezen: die uit *Instellingen → Systeem → AI Task*, anders de eerste geschikte.
- In *Instellingen → Bonnetje scannen* kun je de AI Task ook zelf kiezen; je ziet welke er gebruikt wordt.
- Is er geen geschikte AI Task, dan krijg je een duidelijke Nederlandse melding met uitleg wat je moet doen.

## [0.11.1]

### Verbeterd
- De vier tegels bovenaan het paneel zijn klikbaar: *vaste zoektermen* en *op je lijst* openen hun tab,
  *verloopt binnenkort* toont wat vandaag of morgen afloopt en *hoogste korting* toont alle
  aanbiedingen met de hoogste korting eerst.
- Bon toevoegen kan nu ook met een bestaande foto of screenshot, bijvoorbeeld een digitale bon uit de
  AH- of Jumbo-app. Op de computer kun je een afbeelding ook naar de bespaarteller slepen of plakken
  (Ctrl+V).

## [0.11.0]

### Nieuw
- **Bonnetje scannen**: maak in de bespaarteller of de boodschappenkaart een foto van je kassabon.
  De AI Task van Home Assistant leest de bon (bijv. met Google Gemini, OpenAI, Claude of lokaal
  Ollama). BonusScanner koppelt de regels aan wat je hebt afgevinkt; na jouw controle tellen de
  echte bedragen en kortingen van de bon, in plaats van schattingen. Korting op de bon voor iets
  dat niet op je lijst stond, kun je ook meetellen. Foto's worden na 30 dagen gewist.
- Instellingen → Bonnetje scannen: kies welke AI Task gebruikt wordt.

## [0.10.1]

### Opgelost
- Het getal bij de tab Favorieten telt nu favorieten die in de aanbieding zijn, niet het aantal acties.

## [0.10.0]

### Nieuw
- **Favorieten**: een eigen tab in het paneel. Per product stel je extra zoekwoorden, winkels, een
  normale prijs en een drempel in (minimaal % korting, maximaal € per stuk of alleen topdeals). Een
  ster bij een aanbieding maakt er direct een favoriet van.
- **Prijshistorie en topdeals**: BonusScanner houdt per favoriet bij welke acties er waren. Een actie
  bij de beste 20%, of met de laagste prijs per stuk in een half jaar, is een topdeal. Per favoriet
  zie je een staafje per week en hoe vaak het product bij welke winkel in de aanbieding is.
- **Favorieten-alarm**: meldingen voor favorieten die de drempel halen, de sensor "Favorieten in de
  aanbieding" en het event `bonusscanner_favorite_deal` voor eigen automatiseringen.
- **Bespaarteller**: afvinken van een item met actie telt als besparing. Zonder stukprijs vraagt de
  boodschappenkaart naar de normale prijs; anders wordt er geschat (≈) met de prijs van je favoriet,
  een eerder ingevulde prijs of de historie. Nieuwe sensor "Bespaard deze maand".
- **Algemene acties**: "Alle Grolsch, Amstel, Bavaria of Warsteiner" vindt nu ook "Amstel Radler".
  Met **Klopt** of **Hoort er niet bij** leert BonusScanner per product welke acties erbij horen;
  alle keuzes staan onder Instellingen → Geleerde keuzes.
- Assist: "Is er iets van mijn favorieten in de aanbieding?" en "Hoeveel heb ik deze maand bespaard?".
- Aanbiedingenkaart: `mode: favorieten`.

## [0.9.2]

### Verbeterd
- Assist-antwoorden zijn duidelijker: elke aanbieding is een eigen genummerde zin met de winkel
  vooraan ("Eén, bij Albert Heijn: …. Twee, bij Plus: …").
- Betere uitspraak: "PLUS" wordt "Plus", "1+1" wordt "1 plus 1" en "%" wordt "procent";
  sterretjes en toelichtingen tussen haakjes worden niet voorgelezen.

## [0.9.1]

### Verbeterd
- Acties zonder percentage tellen nu goed mee bij het sorteren op korting: "2e gratis" en "1+1"
  gelden als 50%, "2e halve prijs" als 25%, "3 halen 2 betalen" als 33%, en "2 voor € 3" wordt
  vergeleken met de oude prijs. Het paneel toont dat percentage ook als label.

## [0.9.0]

### Nieuw
- **Assist**: vraag "Wat is er in de aanbieding?", "Is koffie in de aanbieding?", "Wat van mijn
  boodschappenlijst is in de aanbieding?" of "Waar is mijn boodschappenlijst het goedkoopst?".
  De Nederlandse zinnen zet je aan of uit in het paneel; een AI-assistent kan de vragen ook
  zonder die zinnen gebruiken.

## [0.8.0]

### Nieuw
- **Meldingen**: pushberichten als iets van je vaste zoektermen of boodschappenlijst in de
  aanbieding is. Volledig in te stellen in het paneel: naar welk apparaat, op vaste dagen en tijd
  of direct bij een nieuwe aanbieding, over welke bron, alleen nieuwe aanbiedingen, en een
  testknop.
- Aanbiedingenkaart: winkels uitsluiten in alleen die kaart (`exclude_stores`), net als in de
  boodschappenlijstkaart.

## [0.7.1]

### Nieuw
- Boodschappenlijstkaart: optie om alle aanbiedingen per item standaard open te klappen
  (`expand_deals`).
- Boodschappenlijstkaart: winkels uitsluiten in alleen deze kaart (`exclude_stores`); de
  algemene winkelfilter blijft ongewijzigd.

## [0.7.0]

### Nieuw
- Nieuwe kaart **BonusScanner boodschappenlijst** (`custom:bonusscanner-list-card`): je
  to-do-lijst met per item de beste aanbieding. Toevoegen, aanpassen, afvinken en verwijderen
  direct in de kaart.

### Gewijzigd
- De kaart **BonusScanner aanbiedingen** (`custom:bonusscanner-card`) toont standaard alleen de
  vaste zoektermen. Een bestaande kaart met `mode: beide` of `mode: lijst` blijft werken.

## [0.6.2]

### Nieuw
- Alle 15 winkels hebben nu een eigen `bsi:`-icoon: Jumbo, PLUS, DekaMarkt, Hoogvliet,
  Spar, Etos, Action, Gall & Gall en Makro zijn erbij.
- Winkeltegels in de huisstijl van de winkel (bijv. zwart op geel voor Jumbo).
- PLUS, Lidl en Aldi in volle kleur op de winkeltegels.
- Nieuwe, tweekleurige iconen voor Lidl en Gall & Gall en een strakkere Aldi.
- Release notes: bij elke update zie je in Home Assistant wat er veranderd is.

## [0.6.1]

### Nieuw
- Versienummer zichtbaar in HACS (automatische GitHub-release) en bij het apparaat.

## [0.6.0]

### Nieuw
- Treffers staan op hoogste korting, in paneel, dashboardkaart en sensor.
  Bij acties als "1+1 gratis" telt de effectieve korting.
- `bsi:`-iconset met winkellogo's (Albert Heijn, Aldi, Lidl, Kruidvat, Vomar, Dirk),
  ook te gebruiken in eigen kaarten, bijv. `icon: bsi:kruidvat`.

### Verbeterd
- Dashboardkaart toont alle winkeliconen.
- Kleine winkeliconen als laatste terugval; mislukte winkels worden opnieuw geprobeerd.

## [0.5.1]

### Verbeterd
- Zoektermen vinden ook samenstellingen (bijv. "koffie" in "koffiepads").
- Melding als treffers door je winkel- of weekfilter verborgen zijn.

## [0.5.0]

### Nieuw
- Nieuw paneel met tegels, tabbladen en instellingen; alle instellingen in de UI.
- Dashboardkaart `custom:bonusscanner-card`.
- Officiële winkeliconen worden automatisch opgehaald.
