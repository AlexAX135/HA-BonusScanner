# HA BonusScanner

Custom integration die supermarktaanbiedingen uit [Bonusscanner](https://github.com/Siebekoo/bonusscanner)
in Home Assistant brengt. Hij zoekt op twee manieren:

- **Vaste zoektermen**: producten die je altijd in de gaten wilt houden (`koffie`, `pepsi max`).
- **Je boodschappenlijst**: voor elk openstaand item op de gekozen to-do-lijsten wordt
  gekeken of het ergens in de aanbieding is. Verandert je lijst, dan wordt direct opnieuw gezocht.

Welke winkels meedoen stel je in bij de integratie. Alle treffers zie je in het paneel
**BonusScanner** in de zijbalk, waar je een aanbieding met één klik op je lijst zet.

Bonusscanner verzamelt de aanbiedingen van o.a. Albert Heijn, Jumbo, Lidl, Aldi, PLUS,
Dirk, Hoogvliet, DekaMarkt, Vomar, Spar, Etos, Kruidvat, Action, Gall & Gall en Makro.

## Installeren

**Via Marketplace (HACS)**

1. Ga naar *Instellingen → Marketplace* (of HACS in oudere versies) → menu → *Aangepaste repositories*.
2. Voeg `https://github.com/AlexAX135/HA-BonusScanner` toe als type *Integratie*.
3. Installeer **HA BonusScanner** en herstart Home Assistant.

**Handmatig:** kopieer `custom_components/bonusscanner` naar je `config/custom_components/` en herstart.

## Instellen

*Instellingen → Apparaten & diensten → Integratie toevoegen → HA BonusScanner*

Je geeft alleen een naam en de bron op (standaard `https://siebekoo.github.io/bonusscanner/deals.json`;
heb je de Bonusscanner-repo geforkt, vul dan je eigen URL in). Al het andere stel je in via het
paneel **BonusScanner** in de zijbalk, tabblad *Instellingen*:

- **Vaste zoektermen**, bv. `koffie`, `pepsi max`. Hoofdletters en accenten maken niet uit. Elk woord moet in de titel
  voorkomen; woorden van 4+ letters ook midden in een woord (`bonen` vindt `koffiebonen`), kortere
  alleen aan het begin (`ei` vindt `eieren` maar niet `zeilen`).
- **Boodschappenlijsten**: vink je to-do-lijsten aan. Een aantal vooraan een item (`2 melk`, `3x pepsi`)
  wordt genegeerd.
- **Winkels die meedoen**: vink aan welke winkels je wilt zien.
- **Week**: deze week, volgende week of beide.
- **Bron**: de URL van `deals.json`.

Wijzigingen gelden direct, zonder herstart.

## Entiteiten

| Entiteit | Inhoud |
|---|---|
| `sensor.<naam>_vaste_zoektermen` | Aantal treffers voor je vaste zoektermen. Attributen: `deals` (max. 50, met `store`, `title`, `deal_text`, `price_now`, `price_was`, `size`, `valid_from`, `valid_until`, `discount_pct`, `week`, `url`, `match`), `per_store` |
| `sensor.<naam>_boodschappenlijst` | Aantal aanbiedingen voor items op je lijst. Elke deal heeft ook `item` en `todo_entity` |
| `sensor.<naam>_favorieten_in_de_aanbieding` | Aantal acties voor je favorieten die de drempel halen. Elke deal heeft ook `favorite`, `top`, `top_reason` en `meets`; attribuut `top_deals` |
| `sensor.<naam>_bespaard_deze_maand` | Bespaard bedrag deze maand in euro. Attributen: `exact`, `estimated` (geschat), `actions`, `without_price`, `year_total`, `months` |
| `sensor.<naam>_bron_bijgewerkt` | Wanneer Bonusscanner de data voor het laatst vernieuwde (diagnostisch) |

De volledige bron (~640 KB) wordt nooit als attribuut opgeslagen; alleen de treffers.
De lijst met treffers wordt bovendien niet in de recorder-database bewaard.

## Algemene acties ("Alle Amstel …")

Veel acties gelden voor een merk of een rij merken: "Alle Grolsch, Amstel, Bavaria of Warsteiner
multipacks", "Heineken, Grolsch en Amstel Pils (Bijv. …)". BonusScanner herkent die en koppelt ze
ook aan specifiekere producten: "Amstel Radler" op je lijst vindt de Amstel-actie. Winkelnamen en
huismerken (AH, Jumbo, PLUS, …) en soortnamen (pils, bier, krat, …) tellen daarbij niet als merk.

Zo'n treffer krijgt het label *Algemene actie*, met twee knopjes: **Klopt** en **Hoort er niet bij**.
BonusScanner onthoudt je keuze per product en actie, ook als de actie later terugkomt. Je ziet en
herstelt alle keuzes onder *Instellingen → Geleerde keuzes*.

## Favorieten en topdeals

In de tab **Favorieten** volg je producten waar je een mening over hebt. Per favoriet stel je in:

- extra zoekwoorden waaronder hij ook valt (bijv. "amstel, bier") en woorden die niet mogen ("0.0");
- winkels (leeg = je algemene winkels);
- een **normale prijs per stuk**, voor de bespaarteller;
- een **drempel**: minimaal % korting, maximaal € per stuk, of alleen topdeals;
- of je een melding wilt als de drempel gehaald wordt.

Vanaf de eerste dag houdt BonusScanner per favoriet bij welke acties er waren (lokaal, 2 jaar). Na
6 acties weet hij wat normaal is: een actie bij de beste 20% die je zag, of met de laagste prijs per
stuk in een half jaar, is een **topdeal**. Zolang de historie nog leeg is, telt het label "Beste prijs
in 4 weken" uit de bron. Per favoriet zie je een staafje per week van het afgelopen jaar en hoe vaak
het product bij welke winkel in de aanbieding is.

Een ster bij een aanbieding maakt er meteen een favoriet van. Op een dashboard toont
`custom:bonusscanner-card` met `mode: favorieten` de favorieten die de drempel halen. Voor eigen
automatiseringen is er het event `bonusscanner_favorite_deal`, één keer per nieuwe actie die de
drempel haalt (met `favorite`, `store`, `title`, `deal_text`, `discount`, `top`, `valid_until`).

## Bespaarteller

Vink je in een gekozen boodschappenlijst een item af waar een geldige actie bij hoort, dan telt dat
als besparing (weer openzetten draait het terug):

- Met een oude prijs in de actie: het verschil × aantal ("6x" vooraan telt mee).
- Bij acties als "2e gratis" telt alleen wat in de actie valt (5 stuks: 4 in de actie, 2 gratis).
- Zonder stukprijs, zoals bij algemene acties, vraagt de boodschappenkaart bij het afvinken naar de
  **normale prijs per stuk** (overslaan mag). Vul je niets in, dan rekent BonusScanner met de normale
  prijs van de favoriet, een eerder ingevulde prijs, of de laatst bekende prijs uit de historie, en
  telt het bedrag apart als **schatting (≈)**.

Je ziet het totaal per maand in de Favorieten-tab, in de kop van de boodschappenkaart en in
`sensor.<naam>_bespaard_deze_maand`. Prijzen kun je achteraf nog invullen in de lijst "Laatst
afgevinkt".

## Bonnetje scannen

Met **Bonnetje scannen** (in de bespaarteller van de Favorieten-tab, of het bonnetje-icoon in de
boodschappenkaart) maak je een foto van je kassabon of kies je een bestaande foto of screenshot,
bijvoorbeeld een digitale bon uit de AH- of Jumbo-app. Op de computer kun je een afbeelding ook naar
de bespaarteller slepen of plakken (Ctrl+V).

- De foto wordt gelezen door de **AI Task** van Home Assistant. Daarvoor heb je een AI-integratie
  nodig die foto's leest, bijvoorbeeld *Google Generative AI* (de gratis tier volstaat), OpenAI,
  Anthropic of lokaal Ollama met een vision-model. BonusScanner volgt standaard de AI Task uit
  *Instellingen → Systeem → AI Task* (ook als je die later wijzigt). Wil je een andere, kies die dan
  onder *Instellingen → Bonnetje scannen* in het paneel.
- Kortingsregels ("BONUS", "Actie") worden bij het product erboven opgeteld. Elke regel wordt
  gekoppeld aan wat je de dagen ervoor hebt afgevinkt (met voorkeur voor dezelfde winkel), of aan
  een item dat nog open op je lijst staat: dat wordt bij bevestigen afgevinkt als gehaald.
- De prijzen van de bon worden onthouden: per gekoppeld lijstitem, en bij je favorieten als
  *laatst betaald*.
- Je controleert de koppelingen; na **Bevestigen** tellen de bedragen van de bon als exact en
  vervangen ze schattingen (≈). Korting voor iets dat niet op je lijst stond, kun je meetellen.
- Een verwerkte bon kun je verwijderen onder *Verwerkte bonnen* in de Favorieten-tab. Zijn bedragen
  gaan dan uit de bespaarteller en de onthouden prijzen worden teruggezet; afgevinkte items blijven
  afgevinkt.
- De foto staat in je mediamap onder `bonusscanner/bonnen` en wordt na 30 dagen gewist. Bij een
  cloud-AI gaat de foto naar die dienst.

## Meldingen

Onder *Instellingen → Meldingen* in het paneel zet je pushberichten aan:

- **Naar**: je telefoon(s) met de Home Assistant-app (`notify.mobile_app_…`), een andere
  meldingsdienst, of een melding in Home Assistant zelf.
- **Wanneer**: op vaste dagen en een vaste tijd (bijv. maandag 08:00), of direct zodra er een nieuwe
  aanbieding bijkomt. Dat laatste gebeurt na een update van de bron, of als je iets op je lijst zet
  dat in de aanbieding is.
- **Waarover**: favorieten die hun drempel halen (topdeals eerst), vaste zoektermen, je
  boodschappenlijst, of een combinatie, met maximaal *n* aanbiedingen per
  bericht (hoogste korting eerst). Wat al gemeld is, wordt onthouden, zodat je alleen nieuwe
  aanbiedingen krijgt (uit te zetten bij vaste momenten).
- **Stuur testmelding** stuurt meteen een bericht met de huidige aanbiedingen.

Tik je op het bericht, dan opent het BonusScanner-paneel.

## Assist (spraak)

Items op je boodschappenlijst zetten kan Assist zelf al. BonusScanner voegt vragen over aanbiedingen
toe:

| Vraag | Antwoord |
|---|---|
| *Wat is er in de aanbieding?* / *… bij de Jumbo?* | de beste aanbiedingen voor je zoektermen en lijst |
| *Is koffie in de aanbieding?* / *Zijn er aanbiedingen voor pindakaas?* | zoekt in álle aanbiedingen, ook zonder vaste zoekterm |
| *Wat van mijn boodschappenlijst is in de aanbieding?* | per item de beste aanbieding |
| *Waar is mijn boodschappenlijst het goedkoopst?* | de winkel met de meeste items in de aanbieding en de besparing |

Zet in het paneel onder *Instellingen → Assist* de schakelaar aan. BonusScanner zet dan de
Nederlandse zinnen in `custom_sentences/nl/bonusscanner.yaml` en laadt Assist opnieuw; uitzetten haalt
het bestand weer weg. Gebruik je een AI-assistent in Assist (bijv. OpenAI of Anthropic), dan kan die
de vragen ook zonder deze zinnen beantwoorden.

## Dashboardkaarten

De integratie laadt de kaarten automatisch; je hoeft geen resource toe te voegen. Kies op een dashboard
*Kaart toevoegen* en zoek op *BonusScanner*.

**BonusScanner aanbiedingen**: de aanbiedingen voor je vaste zoektermen, hoogste korting eerst.

```yaml
type: custom:bonusscanner-card
title: Aanbiedingen     # optioneel
max_items: 5
show_upcoming: false    # ook aanbiedingen die nog moeten beginnen
stores: [Lidl, Jumbo]   # optioneel, alleen deze winkels
exclude_stores: [action] # optioneel, deze winkels niet tonen (alleen in deze kaart)
```

**BonusScanner boodschappenlijst**: je to-do-lijst met bij elk item de beste aanbieding (hoogste
korting; met `+2` zie je de andere). Je kunt items direct in de kaart toevoegen, aanpassen (klik op de
naam), afvinken en verwijderen. Zoekt BonusScanner nog niet in die lijst, dan zet de knop
*Zoek aanbiedingen* hem erbij.

```yaml
type: custom:bonusscanner-list-card
entity: todo.boodschappen
title: Boodschappen     # optioneel, standaard de naam van de lijst
show_completed: true    # afgevinkte items ingeklapt tonen
expand_deals: false     # alle aanbiedingen per item standaard openklappen
exclude_stores: [action, jumbo]  # winkels niet tonen, alleen in deze kaart
```

## Paneel in de zijbalk

Na het instellen (en een herstart na installatie of update) verschijnt **BonusScanner** in de zijbalk,
met overzichtstegels, de tabbladen *Aanbiedingen*, *Boodschappenlijst* en *Instellingen*, een zoekveld,
filterknoppen per winkel en een knop *Vernieuwen*. Vaste zoektermen voeg je ook direct op het tabblad
*Aanbiedingen* toe of haal je weg met × (alleen voor beheerders).
Met *Op lijst* zet je een aanbieding op een to-do-lijst: standaard op de lijst van die winkel
(`todo.albert_heijn`, `todo.lidl`, ...), of op een lijst die je bovenin kiest. Het aantal en de
winkel komen in de omschrijving, bv. `1× · Albert Heijn · 1+1 gratis · t/m 2026-12-21`.
Ondersteunt de lijst vervaldatums (zoals lokale to-do-lijsten), dan krijgt het item de einddatum
van de aanbieding als vervaldatum.

**Aanbiedingsperiode.** Elke aanbieding toont hoe lang hij nog loopt ("nog 3 dagen · t/m ma 21 dec",
"nog t/m morgen", "laatste dag") of wanneer hij begint ("vanaf di 22 dec"). Aanbiedingen die nog
moeten beginnen staan in een apart blok *Binnenkort*. Verlopen aanbiedingen verdwijnen vanzelf.

**Winkeliconen.** Per winkel zoekt het paneel in deze volgorde naar een icoon:
1. je eigen bestand in `/config/www/bonusscanner/`: `<winkel>.svg` of `.png`, met de winkelnaam in
   kleine letters en `_` voor spaties en tekens, bv. `albert_heijn.svg`, `gall_gall.svg`;
2. het `bsi:`-icoon uit de meegeleverde iconset, in de huisstijl van de winkel (alle 15 winkels).
   Je kunt deze iconen ook in je eigen kaarten gebruiken, bv. `icon: bsi:jumbo`; zie
   [ICONS.md](custom_components/bonusscanner/frontend/ICONS.md);
3. het officiële icoon van de website van de winkel. Je eigen Home Assistant haalt dat op
   (bij voorkeur SVG, anders het grootste PNG-icoon) en bewaart het in `/config/bonusscanner/icons/`.
   SVG's met scripts worden geweigerd;
4. een gekleurd blokje met de beginletters.

De merken en logo's zijn eigendom van de betreffende winkels en worden alleen gebruikt om de winkel
aan te duiden.

## Voorbeeld: treffers automatisch op je to-do-lijst per winkel

Werk je met een lokale to-do-lijst per winkel (`todo.albert_heijn`, `todo.lidl`, ...),
dan zet deze automatisering nieuwe treffers erop, met aantal en winkel in de omschrijving:

```yaml
triggers:
  - trigger: state
    entity_id: sensor.bonusscanner_vaste_zoektermen
actions:
  - repeat:
      for_each: "{{ state_attr('sensor.bonusscanner_vaste_zoektermen', 'deals') or [] }}"
      sequence:
        - variables:
            lijst: "todo.{{ repeat.item.store | slugify }}"
        - condition: template
          value_template: "{{ states(lijst) not in ['unknown', 'unavailable'] }}"
        - action: todo.get_items
          target:
            entity_id: "{{ lijst }}"
          data:
            status: needs_action
          response_variable: huidig
        - condition: template
          value_template: >
            {{ repeat.item.title not in (huidig[lijst]['items'] | map(attribute='summary') | list) }}
        - action: todo.add_item
          target:
            entity_id: "{{ lijst }}"
          data:
            item: "{{ repeat.item.title }}"
            description: >
              1× · {{ repeat.item.store }} · {{ repeat.item.deal_text or 'aanbieding' }}
              {%- if repeat.item.valid_until %} · t/m {{ repeat.item.valid_until }}{% endif %}
```

## Ontwikkelen

```bash
pip install -r requirements_test.txt
pytest
```

## Bron en disclaimer

De data komt van het community-project Bonusscanner, dat de websites van winkels scrapet.
Het kan dus stukgaan als een winkel iets verandert of als het project stopt. Deze
integratie is niet verbonden aan een van de genoemde winkels.

## Licentie

MIT, zie [LICENSE](LICENSE).
