<p align="center">
  <img src="https://raw.githubusercontent.com/k4b-labs/teco_web/main/docs/brand/logo@2x.png" alt="Teco WEB" width="360">
</p>

<p align="center">
  <a href="https://my.home-assistant.io/redirect/marketplace_repository/?owner=k4b-labs&repository=teco_web&category=integration"><img src="https://my.home-assistant.io/badges/marketplace_repository.svg" alt="Open in Home Assistant Marketplace"></a>
  <a href="https://github.com/k4b-labs/teco_web/releases"><img src="https://img.shields.io/github/v/release/k4b-labs/teco_web" alt="Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/k4b-labs/teco_web" alt="License"></a>
</p>

<p align="center">
  Do you like my work? I'll be glad for any support. ❤️<br>
  <a href="https://github.com/sponsors/k4b-labs"><img src="https://img.shields.io/badge/Sponsor_on-GitHub_Sponsors-ea4aaa?style=for-the-badge&logo=githubsponsors&logoColor=white" alt="Sponsor on GitHub Sponsors"></a>
</p>

# Teco WEB

*[Česky ↓](#cesky)*

A Home Assistant integration that reads and controls **Tecomat** PLC controllers (e.g. heat pumps) through their built-in **web pages**, the same pages you see in a browser. No Node-RED, MQTT or PLC program changes needed.

## Features

- **Enter only the address, username and password.** The integration detects the login method (none, HTTP Basic, form with a SHA1(cookie + password) hash and other variants), the start page and all controller pages by itself.
- **Finds variables and controls.** Variable types come from the variable name, controls (switches, up/down arrows, direct value input) from the page layout, labels from their position on the page.
- **Templates with verified names.** When the pages match a known template, entities get verified names, units and icons. Other variables that are not in the template are added only with the option **Also add other found variables** (as disabled entities).
- **Safe control.** Arrows are pressed one step at a time and the value is read back after each press. The integration detects reversed arrows and the PLC limit. Switches are verified after writing. Control can be turned off completely in the settings.
- **Gentle on the PLC.** Requests are spaced out, pages are cached (a HA restart does not scan them again) and the full scan runs in the background and then once a day.

Supported platforms: sensor, binary sensor, switch, number, select, button.

## Installation

[![Open in Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=k4b-labs&repository=teco_web&category=integration)

1. **Settings → Marketplace**, search for **Teco WEB** and install it. (Until the integration is in the default catalog: ⋮ → Custom repositories → `https://github.com/k4b-labs/teco_web`, type Integration.)
2. Restart Home Assistant.
3. **Settings → Devices & services → Add integration → Teco WEB.**

Requires Home Assistant 2026.11 or newer.

<!-- ha-marketplace:exclude-start -->
**Manual:** copy the `custom_components/teco_web` folder from the [latest release](https://github.com/k4b-labs/teco_web/releases) to `/config/custom_components/teco_web` and restart HA.
<!-- ha-marketplace:exclude-end -->

## Setup dialog

| Field | Meaning |
|---|---|
| Address | IP or hostname of the controller, or a full address with port (`http://regulator.local:8080`) |
| Username, password | the same as on the controller's web page |
| Entity prefix | beginning of the `entity_id`, e.g. `teco_` → `sensor.teco_tuv_teplota` |
| Device name | how the device is named in HA (default "Heat pump") |
| Allow control | off = everything is read-only |
| Scan interval | how often to read values, 5–3600 s (default 60 s) |

After login the integration goes through the controller's pages and a progress bar shows how far it is:

- **The controller matches a known template:** only the necessary pages are read (about a minute). The other pages are scanned in the background after setup.
- **No template:** all pages are scanned right away. Depending on the controller (number of pages, speed) this can take tens of minutes. There is no time limit, keep the dialog open.

At the end a summary shows the number of pages, variables, entities and controls.

## Options after setup

In the integration **Options** you can change the prefix, device name and scan interval, turn control off, or turn on **Also add other found variables** (variables outside the template; they are added as disabled and removed again when the option is turned off).

The **Rescan pages** button on the device is useful when the installer changes the controller's pages. It also happens automatically once a day.

Disabled entities are found on the device under **Entities → … additional entities are not shown**, or in **Settings → Entities** with the filter for disabled entities.

## Arrows in a dashboard

For your own "up / down" buttons there is the **`teco_web.step`** action. It changes the value by one step, just like pressing the arrow on the controller's page. Quick repeated clicks add up.

```yaml
tap_action:
  action: perform-action
  perform_action: teco_web.step
  target:
    entity_id: number.teco_tuv_pozadovana_teplota
  data:
    direction: up   # or down
```

## Templates

A template is a JSON file in `custom_components/teco_web/templates/` with a list of known variables: name, entity type, unit, icon and way of control. The integration uses it when it finds at least 60 % of its variables on the controller's pages.

Included templates:

- **Exinen Smart House TZB** (heat pump with a Tecomat controller).

Do you have a different controller and want a template for it? Open an [issue](https://github.com/k4b-labs/teco_web/issues) and attach the integration **diagnostics** (Devices & services → Teco WEB → ⋮ → Download diagnostics). Neither password nor username is in it.

## Troubleshooting

- **Cannot connect:** check that the controller's pages open in a browser on a computer in the same network as HA.
- **Wrong username or password:** use the same credentials as on the controller's web page.
- **Unknown login method:** please open an issue with the diagnostics.
- **Debug log:** add to `configuration.yaml`

  ```yaml
  logger:
    logs:
      custom_components.teco_web: debug
  ```

## Support the project

The integration is free and open source. If you like my work and it saves you time, I'll be glad for your support via GitHub Sponsors. One-time or monthly, GitHub takes no fee from donations by individuals. Once a month the integration reminds you of the support with a notification; turn it off in the integration settings (Configure).

<p align="center"><a href="https://github.com/sponsors/k4b-labs"><img src="https://img.shields.io/badge/Sponsor_on-GitHub_Sponsors-ea4aaa?style=for-the-badge&logo=githubsponsors&logoColor=white" alt="Sponsor on GitHub Sponsors"></a></p>

## Disclaimer

This is not an official product of Teco a.s. or of the heat pump manufacturers. Tecomat and Teco are trademarks of their respective owners and are used only to indicate which controllers the integration works with. You write to the controller at your own risk; settings locked by the installer are not changed by the integration.

## License

[MIT](LICENSE) © K4B Labs

---

<a id="cesky"></a>

# Teco WEB (česky)

*[English ↑](#readme)*

Integrace pro Home Assistant, která čte a ovládá regulátory **Tecomat** (např. tepelná čerpadla) přes jejich **webové stránky**, stejné, jaké vidíte v prohlížeči. Nepotřebuje Node-RED, MQTT ani úpravy programu v PLC.

<p align="center">
  Líbí se vám moje práce? Budu rád za jakoukoli podporu. ❤️<br>
  <a href="https://github.com/sponsors/k4b-labs"><img src="https://img.shields.io/badge/Podpořit_na-GitHub_Sponsors-ea4aaa?style=for-the-badge&logo=githubsponsors&logoColor=white" alt="Podpořit na GitHub Sponsors"></a>
</p>

## Co umí

- **Stačí adresa, jméno a heslo.** Integrace si sama zjistí způsob přihlášení (bez přihlášení, HTTP Basic, formulář s heslem jako SHA1(cookie + heslo) i jiné varianty), úvodní stránku a všechny stránky regulátoru.
- **Najde proměnné a ovládání.** Typ proměnné pozná z jejího názvu, ovládací prvky (přepínače, šipky nahoru/dolů, přímé zadání hodnoty) z vzhledu stránky a popisky podle polohy na stránce.
- **Šablony s ověřenými názvy.** Když stránky odpovídají známé šabloně, entity dostanou ověřené názvy, jednotky a ikony. Další proměnné, které v šabloně nejsou, přidá jen volba **Přidat i ostatní nalezené proměnné** (jako zakázané entity).
- **Bezpečné ovládání.** Šipky se „mačkají“ po jednom a po každém stisku se hodnota přečte zpět. Integrace pozná obráceně zapojené šipky i limit PLC. Přepínače se po zápisu ověří. Ovládání jde v nastavení úplně vypnout.
- **Šetrná k regulátoru.** Mezi požadavky dělá pauzy, stránky si uloží (restart HA je znovu neprochází) a úplné prohledání pouští na pozadí a pak jednou denně.

Podporované platformy: senzor, binární senzor, přepínač, číslo, výběr, tlačítko.

## Instalace

[![Otevřít v Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=k4b-labs&repository=teco_web&category=integration)

1. **Nastavení → Marketplace**, vyhledejte **Teco WEB** a nainstalujte. (Dokud integrace není ve výchozím katalogu: ⋮ → Vlastní repozitáře → `https://github.com/k4b-labs/teco_web`, typ Integrace.)
2. Restartujte Home Assistant.
3. **Nastavení → Zařízení a služby → Přidat integraci → Teco WEB.**

Vyžaduje Home Assistant 2026.11 nebo novější.

<!-- ha-marketplace:exclude-start -->
**Ručně:** složku `custom_components/teco_web` z [posledního vydání](https://github.com/k4b-labs/teco_web/releases) zkopírujte do `/config/custom_components/teco_web` a restartujte HA.
<!-- ha-marketplace:exclude-end -->

## Okno při přidání

| Pole | Význam |
|---|---|
| Adresa | IP nebo hostname regulátoru, případně celá adresa s portem (`http://regulator.local:8080`) |
| Uživatelské jméno, heslo | stejné jako na webu regulátoru |
| Předpona entit | začátek `entity_id`, např. `teco_` → `sensor.teco_tuv_teplota` |
| Název zařízení | jak se zařízení jmenuje v HA (výchozí „Tepelné čerpadlo“) |
| Povolit ovládání | vypnuto = všechno jen ke čtení |
| Interval čtení | jak často číst hodnoty, 5–3600 s (výchozí 60 s) |

Po přihlášení integrace projde stránky regulátoru a ukazatel ukazuje, kolik je hotovo:

- **Regulátor odpovídá známé šabloně:** přečte jen potřebné stránky (zhruba minuta). Ostatní stránky projde na pozadí po přidání.
- **Bez šablony:** projde hned všechny stránky. Podle regulátoru (počet stránek, rychlost) to může trvat i desítky minut. Časový limit není, nechte okno otevřené.

Na konci ukáže shrnutí: počet stránek, proměnných, entit a ovládacích prvků.

## Nastavení po přidání

V **Možnostech** integrace jde změnit předponu, název zařízení, interval čtení, vypnout ovládání nebo zapnout **Přidat i ostatní nalezené proměnné** (proměnné mimo šablonu; přidají se jako zakázané a po vypnutí volby se zase odeberou).

Tlačítko **Prohledat stránky znovu** v zařízení se hodí, když instalační firma změní stránky regulátoru. Samo se to děje jednou denně.

Zakázané entity najdete v zařízení v sekci **Entity → … další entity nejsou zobrazeny** nebo v **Nastavení → Entity** s filtrem na zakázané.

## Šipky v dashboardu

Pro vlastní tlačítka „nahoru / dolů“ je akce **`teco_web.step`**. Změní hodnotu o jeden krok, stejně jako stisk šipky na stránce regulátoru. Rychlé opakované kliknutí se sčítá.

```yaml
tap_action:
  action: perform-action
  perform_action: teco_web.step
  target:
    entity_id: number.teco_tuv_pozadovana_teplota
  data:
    direction: up   # nebo down
```

## Šablony

Šablona je soubor JSON v `custom_components/teco_web/templates/` se seznamem známých proměnných: název, typ entity, jednotka, ikona a způsob ovládání. Integrace ji použije, když na stránkách regulátoru najde aspoň 60 % jejích proměnných.

Dodávané šablony:

- **Exinen Smart House TZB** (tepelné čerpadlo s regulátorem Tecomat).

Máte jiný regulátor a chcete pro něj šablonu? Otevřete [issue](https://github.com/k4b-labs/teco_web/issues) a přiložte **diagnostiku** integrace (Zařízení a služby → Teco WEB → ⋮ → Stáhnout diagnostiku). Heslo ani jméno v ní nejsou.

## Řešení potíží

- **Nelze se připojit:** zkontrolujte, že se stránky regulátoru otevřou v prohlížeči z počítače ve stejné síti jako HA.
- **Špatné jméno nebo heslo:** použijte stejné údaje jako na webu regulátoru.
- **Neznámý způsob přihlášení:** pošlete prosím issue s diagnostikou.
- **Ladicí výpis:** do `configuration.yaml` přidejte

  ```yaml
  logger:
    logs:
      custom_components.teco_web: debug
  ```

## Podpora projektu

Integrace je zdarma a s otevřeným kódem. Pokud se vám moje práce líbí a šetří vám čas, budu rád za podporu přes GitHub Sponsors. Jednorázově i měsíčně, GitHub si z darů od jednotlivců nebere žádný poplatek. Integrace jednou za měsíc připomene podporu upozorněním; vypnete ho v nastavení integrace (Nastavit).

<p align="center"><a href="https://github.com/sponsors/k4b-labs"><img src="https://img.shields.io/badge/Podpořit_na-GitHub_Sponsors-ea4aaa?style=for-the-badge&logo=githubsponsors&logoColor=white" alt="Podpořit na GitHub Sponsors"></a></p>

## Upozornění

Nejde o oficiální produkt firmy Teco a.s. ani výrobců tepelných čerpadel. Názvy Tecomat a Teco jsou ochranné známky svých vlastníků a jsou použity jen k označení, s jakými regulátory integrace spolupracuje. Zápis do regulátoru používáte na vlastní odpovědnost; nastavení, která zamkla instalační firma, integrace nemění.

## Licence

[MIT](LICENSE) © K4B Labs
