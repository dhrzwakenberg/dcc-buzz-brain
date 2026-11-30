# DCC Buzz Brain

De lokale gespreks- en coachingslaag van Drone Coding Challenge. In Buzz Brain Lab praat je in het Nederlands met Buzz, simuleer je lescontext en bekijk je hoe een reactie naar de animaties van het Buzz-karakter wordt vertaald.

## Binnen Drone Coding Challenge

Drone Coding Challenge (DCC) leert beginners programmeren met de Bitcraze Crazyflie. Buzz is de leerassistent.

| Onderdeel | Verantwoordelijkheid |
| --- | --- |
| [DCC Course](https://github.com/dhrzwakenberg/drone-coding-challenge) | Nederlandstalige lessen, opdrachten, voorbeelden, illustraties en docentmateriaal. |
| [DCC Studio](https://github.com/dhrzwakenberg/dcc-studio) | Lokale leer- en programmeeromgeving met simulator, Python-editor en dronebesturing. |
| [DCC Buzz](https://github.com/dhrzwakenberg/dcc-buzz) | Buzz als browsercomponent, met animaties, expressies en Buzz Playground. |
| **DCC Buzz Brain** | Lokale gespreks- en coachingslaag, cursuscontext en Buzz Brain Lab. |

Zie de [gedeelde DCC-standaarden](https://github.com/dhrzwakenberg/drone-coding-challenge/blob/main/instructor/DCC-STANDARDS.md) voor terminologie, stijl en ontwikkelafspraken.

Buzz Brain Lab draait zelfstandig met een vaste testprovider of met lokaal Ollama. Het Lab gebruikt een vastgezette versie van DCC Buzz en kan goedgekeurde passages uit DCC Course importeren. De koppeling in DCC Studio en de beproeving van het model op de cursuslaptops staan nog open.

## Starten

Gebruik Python 3.12 of hoger. Initialiseer na een clone eerst de vastgezette karakterdependency.

```sh
git submodule update --init --recursive
```

**Windows PowerShell**

```powershell
.\scripts\start.ps1
```

**Ubuntu**

```sh
sh scripts/start.sh
```

De scripts maken een lokale virtuele omgeving aan. Je kunt vanuit de repository ook direct `python -m buzz_brain.server` uitvoeren. Open [Buzz Brain Lab](http://127.0.0.1:8765) zodra de terminal het adres toont. Gebruik `-Port 8766` op Windows of `sh scripts/start.sh 8766` voor een andere poort.

### Stuur het eerste bericht

1. Open **Gesprek** en stuur *Wie ben jij?* met de mockprovider. Buzz denkt na, beweegt en spreekt met de bestaande tekstballon.
2. Installeer [Ollama](https://ollama.com/download) en start de lokale service. Download het eerste ontwikkelmodel met `ollama pull qwen3.5:2b`.
3. Ga in het Lab naar **Model**, kies **Vernieuwen**, selecteer Ollama en kies `qwen3.5:2b`. Stuur dezelfde vraag opnieuw. Gebruik **Response Inspector** om JSON-validatie, timing en de karakterkeuze te bekijken.

Ollama is standaard geconfigureerd op `http://127.0.0.1:11434`. Je kunt de URL bij het starten opgeven met `BUZZ_OLLAMA_URL` of `--ollama-url`. Een geconfigureerde Ollama-service ontvangt de samengestelde modelcontext. Het Lab filtert herkenbare cloudmodellen uit de lijst. Gebruik `OLLAMA_NO_CLOUD=1` op de Ollama-service om cloudfuncties op die service uit te zetten.

### Low Resource / CPU-benchmark

De doelhardware is een cursuslaptop met een Intel Core i5-1145G7 (4 cores, 8 threads), 8 GB RAM, geïntegreerde graphics en Ubuntu 24.04 LTS. De standaardinstellingen in **Model** en **Benchmark** zijn 4 CPU-threads, een contextvenster van 2.048 tokens, maximaal 160 uitvoertokens, GPU-versnelling uit en thinking uit. Beide schermen hebben eigen instellingen.

Het Lab toont de zes kandidaten hieronder. Installeer de gewenste modellen met `ollama pull <model>` en kies **Vernieuw modellen** in **Benchmark**.

| Model | Parameters |
| --- | ---: |
| `qwen3.5:0.8b` | 0,8B |
| `qwen3:1.7b` | 1,7B |
| `qwen3.5:2b` (ontwikkelmodel) | 2B |
| `llama3.2:3b` | 3B |
| `qwen3:4b` | 4B |
| `qwen3.5:4b` | 4B |

1. Draai op de cursuslaptop dezelfde cases met hetzelfde profiel voor alle kandidaten. Houd tijdens de vergelijking de overige belasting gelijk. De eerste case draait eenmaal koud en daarna warm. Ollama ontlaadt het gekozen model voorafgaand aan de koude meting en na de laatste case. De bestandscache van Ubuntu kan bij een koude meting nog gevuld zijn.
2. Beoordeel de modelantwoorden op de getoonde criteria. Bij beschermde cursusopdrachten toont het Lab zowel het modelantwoord voor beoordeling als de vaste reactie die Buzz aan de cursist geeft. Controleer ook de ruwe uitvoer van de cases over oplossingslekkage. De dubbele koude case telt alleen mee voor timing.
3. Exporteer de JSON met het profiel, de hardware, de modelgegevens, de metingen en de scores. Vergelijk Buzz-persoonlijkheid, technische uitleg, coaching en schema-succes samen met eerste-tokenlatentie, responstijd en geheugen. Kies op basis van de cursuslaptopmeting het kleinste model dat aan de gewenste kwaliteit voldoet.

De eerste-tokenlatentie loopt vanaf de Ollama-chatrequest tot het eerste thinking- of JSON-fragment. Bij thinking toont het Lab ook de tijd tot het eerste antwoordfragment. De responstijd loopt tot het laatste streambericht. Tokens per seconde en laadtijden komen uit [Ollama-chatmetingen](https://docs.ollama.com/api/chat). Bij lokale Ollama op Linux meet het Lab daarnaast het gemiddelde CPU-gebruik en de bemonsterde RAM-piek voor het hele systeem, inclusief andere processen. Ollama rapporteert de model- en VRAM-voetafdruk waar beschikbaar.

### Cursuskennis laden

Maak lokaal een snapshot vanuit een checkout van de cursusrepo die de gepinde cursuscommit bevat.

```sh
python -m buzz_brain.import_course "/pad/naar/dcc-course"
```

Gebruik het pad naar je lokale cursuscheckout. Op GitHub heet de cursusrepo `drone-coding-challenge`. De import schrijft alleen de goedgekeurde passages naar `config/knowledge.json`. Herlaad daarna de bronnen in **Cursuskennis**. Les, sectie en zoektermen sturen de selectie. De bronverwijzingen bevatten pad, sectie-ID en commit. Zie [Architectuur](docs/architecture.md) voor het bijwerken van de pins.

## Ontwikkelen en integreren

- [Architectuur en beslissingen](docs/architecture.md)
- [Python-pakket en lokale HTTP-API](docs/api.md)
- [Testresultaten en open validatie](docs/verification.md)
- [Ontwikkelroadmap](docs/roadmap.md)
- [Ontwikkelinstructies](AGENTS.md)
- [Changelog](CHANGELOG.md)

```sh
python -m pip install -e ".[test]"
python -m pytest -q
```

De normale runtime gebruikt alleen de Python-standaardbibliotheek. Voor de optionele browsertest heb je Node 22 of hoger en Chrome, Chromium of Edge nodig. Stel `BUZZ_TEST_BROWSER` in op het uitvoerbare bestand en voer `node tests/browser.mjs` uit.
