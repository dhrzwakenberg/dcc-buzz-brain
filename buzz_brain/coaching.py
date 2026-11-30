"""Host-owned coaching ladder and authored educational fallbacks."""

from .models import COACHING_TYPES, ModelReply


NEDERLANDS = (
    "Wil je een vraag of aanwijzing om zelf de volgende stap te vinden?",
    "Wat verwachtte je dat er gebeurde, en welke regel of meting wijkt daarvan af?",
    "Verander in gedachten één waarde. Welke uitvoer verwacht je dan, en wat zie je in de console?",
    "Een voorwaarde vergelijkt twee waarden. De uitkomst bepaalt welke tak van je programma wordt uitgevoerd.",
    "Denk aan een denkbeeldige thermostaat: bij 17 graden is de vraag ‘lager dan 18?’ waar. Welke vergelijking kun je in jouw situatie aanwijzen?",
    "Laat je docent je laatste poging en de uitvoer zien. Benoem erbij welk deel je al begrijpt en waar je vastloopt.",
)
ENGLISH = (
    "Would you like a question or a clue to help you find the next step?",
    "What did you expect, and which line or measurement differs from that expectation?",
    "Change one value on paper. What output would you expect, and what does the console show?",
    "A condition compares values. Its result decides which branch of your program runs.",
    "Imagine a thermostat: at 17 degrees, ‘below 18?’ is true. Which comparison can you identify in your situation?",
    "Show your instructor your last attempt and its output. Point out what you understand and where you got stuck.",
)
VECTOR_NL = (
    NEDERLANDS[0],
    "Welke as beschrijft vy? Teken eens een pijl en voorspel wat er verandert als alleen de richting over die as omkeert.",
    "Teken de beweging langs x en y als twee pijlen. Vergelijk vóór en na de botsing en let op welke component gelijk moet blijven.",
    "Het teken van een snelheidscomponent geeft de richting op die as aan. De absolute waarde geeft de grootte van de snelheid langs die as aan.",
    "Op een horizontale getallenlijn wijst +2 naar rechts en −2 naar links. De lengte van de pijl blijft gelijk. Welke pijl past bij jouw schets?",
    NEDERLANDS[5],
)
VECTOR_EN = (
    ENGLISH[0],
    "Which axis does vy describe? Draw an arrow and predict what happens if the direction on that axis reverses.",
    "Draw the x and y components. Compare before and after the bounce and identify the component that should stay the same.",
    "The sign of a velocity component gives its direction along the axis. Its absolute value gives its speed along that axis.",
    "On a number line, +2 points right and −2 points left. Both arrows have the same length. Which arrow fits your sketch?",
    ENGLISH[5],
)


def plan(request, earlier_levels):
    if request.mode not in ("coaching", "reflection") and not request.context.challenge:
        return None
    next_level = max(earlier_levels, default=0) + 1
    if request.mode == "reflection":
        next_level = 1
    level = min(request.context.allowed_hint_level, next_level)
    return {"type": COACHING_TYPES[level], "hint_level": level}


def authored_reply(request, coaching):
    english = request.language == "en"
    if coaching is None and request.mode == "debugging":
        text = ("Which line does the traceback point to? Which values do you expect to be available there?"
                if english else "Naar welke regel wijst de traceback? Welke waarden verwacht je dat daar beschikbaar zijn?")
        return ModelReply(text, "curious", 0.5, "tilt", "console")
    if coaching is None and request.mode == "educational":
        text = ("Which part would you like to understand first? Tell me one thing you already expect the code to do."
                if english else "Welk onderdeel wil je eerst begrijpen? Noem één ding dat je verwacht dat de code doet.")
        return ModelReply(text, "curious", 0.5, "tilt")
    if coaching is None:
        text = ("I can't reach my local model right now. We can still work through a course question with fixed hints."
                if english else "Mijn lokale model reageert even niet. Bij een cursusvraag kan ik je wel met een vaste hint helpen.")
        return ModelReply(text, "neutral")

    level = coaching["hint_level"]
    topic = f"{request.context.lesson} {request.context.challenge} {request.message}".lower()
    vector = any(term in topic.split() for term in ("pong", "vy", "vx", "vector", "vectoren"))
    ladder = (VECTOR_EN if english else VECTOR_NL) if vector else (ENGLISH if english else NEDERLANDS)
    text = ladder[level]
    if request.mode == "reflection" and level == 1:
        text = ("What did you change, what did you observe, and how would you explain the difference?"
                if english else "Wat heb je veranderd, wat zag je gebeuren en hoe verklaar je het verschil?")
    if request.mode == "debugging" and level == 1:
        text = ("Which line does the traceback point to? Which names are already defined before that line?"
                if english else "Naar welke regel wijst de traceback? Welke namen hebben vóór die regel al een waarde gekregen?")
    attention = "console" if request.mode == "debugging" and level in (1, 2) else "none"
    return ModelReply(text, "curious", 0.5, "tilt" if level == 1 else "none", attention)


def model_reply(request, message):
    if request.mode == "debugging":
        target = "console" if request.context.diagnostics or request.context.console else "code_editor"
        if target == "code_editor" and not (request.context.code or request.context.selected_code):
            target = "none"
        return ModelReply(message, "curious", 0.5, "tilt", target)
    if request.mode == "educational":
        target = "lesson" if request.context.lesson else "none"
        return ModelReply(message, "curious", 0.5, "tilt", target)
    return ModelReply(message, "amused", 0.55, "nod") if request.preset == "playful" else ModelReply(
        message, "friendly", 0.35 if request.preset == "calm" else 0.5, "nod",
    )
