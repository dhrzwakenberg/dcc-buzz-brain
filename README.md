# Buzz Brain Lab

Buzz Brain is de lokale gesprekslaag voor de Drone Coding Challenge. Het Lab combineert de bestaande geanimeerde Buzz met een lokaal Ollama-model of een vaste mockprovider. Je kunt Nederlands met Buzz praten, een lescontext simuleren en inspecteren wat het model kreeg en hoe zijn antwoord naar de bestaande Buzz-animaties werd vertaald.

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
2. Installeer [Ollama](https://ollama.com/download) en start de lokale service. Download zelf het eerste testmodel met `ollama pull qwen3:4b`. Zet Ollama desgewenst op lokaal gebruik met [de instelling voor cloudfuncties](https://docs.ollama.com/faq#how-do-i-disable-ollamas-cloud-features).
3. Ga in het Lab naar **Model**, kies **Vernieuwen**, selecteer Ollama en kies `qwen3:4b`. Stuur dezelfde vraag opnieuw. Gebruik **Response Inspector** om JSON-validatie, timing en de karakterkeuze te bekijken.

Ollama is standaard geconfigureerd op `http://127.0.0.1:11434`. Je kunt de URL bij het starten opgeven met `BUZZ_OLLAMA_URL` of `--ollama-url`. Een geconfigureerde Ollama-service ontvangt de samengestelde modelcontext. Het Lab filtert herkenbare cloudmodellen uit de lijst. Gebruik `OLLAMA_NO_CLOUD=1` op de Ollama-service om cloudfuncties op die service uit te zetten.

Voor een eerste modelvergelijking biedt het [modelregister](https://ollama.com/search) de kandidaten `qwen3:1.7b`, `qwen3:4b`, `qwen3:8b` en `llama3.2:3b`. **Benchmark** gebruikt dezelfde vragen en instellingen per gekozen model en exporteert gemeten waarden, antwoorden en je beoordelingen. De Ollama-metingen worden pas ingevuld nadat je het model daadwerkelijk hebt gedraaid.

### Cursuskennis laden

Maak lokaal een snapshot vanuit een checkout van de cursusrepo die de gepinde cursuscommit bevat.

```sh
python -m buzz_brain.import_course "/pad/naar/drone-coding-challenge"
```

Voor deze Windows-werkmap is het cursuspad `../../Drone Coding Challenge`. De import schrijft alleen de goedgekeurde passages naar `config/knowledge.json`. Herlaad daarna de bronnen in **Cursuskennis**. Les, sectie en zoektermen sturen de selectie. De bronverwijzingen bevatten pad, sectie-ID en commit. Zie [Architectuur](docs/architecture.md) voor het bijwerken van de pins.

## Ontwikkelen en integreren

- [Architectuur en beslissingen](docs/architecture.md)
- [Python-pakket en lokale HTTP-API](docs/api.md)
- [Testresultaten en open validatie](docs/verification.md)
- [Ontwikkelroadmap](docs/roadmap.md)
- [Ontwikkelinstructies](AGENTS.md)

```sh
python -m pip install -e ".[test]"
python -m pytest -q
```

De normale runtime gebruikt alleen de Python-standaardbibliotheek. Voor de optionele browsertest heb je Node 22 of hoger en Chrome, Chromium of Edge nodig. Stel `BUZZ_TEST_BROWSER` in op het uitvoerbare bestand en voer `node tests/browser.mjs` uit.
