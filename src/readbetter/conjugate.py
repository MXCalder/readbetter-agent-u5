"""Tabla de conjugación de un verbo inglés, generada por reglas (sin modelo: instantánea, gratis y sin inventar).

conjugation(selection, context) reconoce el verbo de una selección corta («walks», «she walks», «fled», «I beseech»),
obtiene su forma base y arma los tiempos principales con sus personas. Si no hay evidencia de que sea verbo, devuelve None.
"""
from __future__ import annotations

import re

# base, pasado, participio (si hay dos formas válidas: «a/b», la primera es la más común)
_IRREGULAR_TABLE = """
arise arose arisen; awake awoke awoken; be was/were been; bear bore borne; beat beat beaten; become became become;
begin began begun; bend bent bent; beseech besought/beseeched besought/beseeched; bet bet bet; bid bid bid; bind bound bound;
bite bit bitten; bleed bled bled; blow blew blown; break broke broken; breed bred bred; bring brought brought;
build built built; burn burnt/burned burnt/burned; burst burst burst; buy bought bought; cast cast cast; catch caught caught;
choose chose chosen; cling clung clung; come came come; cost cost cost; creep crept crept; cut cut cut; deal dealt dealt;
dig dug dug; do did done; draw drew drawn; dream dreamt/dreamed dreamt/dreamed; drink drank drunk; drive drove driven;
dwell dwelt dwelt; eat ate eaten; fall fell fallen; feed fed fed; feel felt felt; fight fought fought; find found found;
flee fled fled; fling flung flung; fly flew flown; forbid forbade forbidden; forget forgot forgotten; forgive forgave forgiven;
forsake forsook forsaken; freeze froze frozen; get got got/gotten; give gave given; go went gone; grind ground ground;
grow grew grown; hang hung hung; have had had; hear heard heard; hide hid hidden; hit hit hit; hold held held; hurt hurt hurt;
keep kept kept; kneel knelt knelt; know knew known; lay laid laid; lead led led; lean leant/leaned leant/leaned;
leap leapt/leaped leapt/leaped; learn learnt/learned learnt/learned; leave left left; lend lent lent; let let let; lie lay lain;
light lit lit; lose lost lost; make made made; mean meant meant; meet met met; mistake mistook mistaken; overcome overcame overcome;
overtake overtook overtaken; pay paid paid; put put put; quit quit quit; read read read; rid rid rid; ride rode ridden;
ring rang rung; rise rose risen; run ran run; say said said; see saw seen; seek sought sought; sell sold sold; send sent sent;
set set set; sew sewed sewn; shake shook shaken; shed shed shed; shine shone shone; shoot shot shot; show showed shown;
shrink shrank shrunk; shut shut shut; sing sang sung; sink sank sunk; sit sat sat; slay slew slain; sleep slept slept;
slide slid slid; sling slung slung; smite smote smitten; speak spoke spoken; speed sped sped; spend spent spent; spin spun spun;
spit spat spat; split split split; spread spread spread; spring sprang sprung; stand stood stood; steal stole stolen;
stick stuck stuck; sting stung stung; stink stank stunk; stride strode stridden; strike struck struck; strive strove striven;
swear swore sworn; sweep swept swept; swell swelled swollen; swim swam swum; swing swung swung; take took taken;
teach taught taught; tear tore torn; tell told told; think thought thought; throw threw thrown; thrust thrust thrust;
tread trod trodden; understand understood understood; undertake undertook undertaken; uphold upheld upheld; upset upset upset;
wake woke woken; wear wore worn; weave wove woven; weep wept wept; win won won; wind wound wound; withdraw withdrew withdrawn;
withhold withheld withheld; withstand withstood withstood; wring wrung wrung; write wrote written; foresee foresaw foreseen;
foretell foretold foretold; befall befell befallen; beget begot begotten; behold beheld beheld; outrun outran outrun;
oversee oversaw overseen; mislead misled misled; rebuild rebuilt rebuilt; retake retook retaken; arise arose arisen
"""
IRREGULAR: dict[str, tuple[str, str]] = {}
for _item in _IRREGULAR_TABLE.replace("\n", " ").split(";"):
    if _item.strip():
        _b, _p, _pp = _item.split()
        IRREGULAR[_b] = (_p, _pp)
_FORM_TO_BASE: dict[str, str] = {}
for _b, (_p, _pp) in IRREGULAR.items():
    for _f in [*_p.split("/"), *_pp.split("/")]:
        _FORM_TO_BASE.setdefault(_f, _b)

# verbos frecuentes cuya base termina en «e» muda: deciden entre «hop(e)», «decid(e)»… al quitar -ed / -ing
_E_VERBS = set("""
abate abide accommodate accuse achieve acknowledge acquire activate admire adore advance advertise advise advocate agree
allocate amaze amuse analyse analyze announce anticipate appreciate approve argue arrange arrive articulate assemble assume
assure attribute bake balance bathe behave believe bounce breathe browse bruise calculate capture care carve cause cease
celebrate challenge change charge chase choke circulate cite clothe collaborate collapse combine commemorate commence
communicate compare compensate compete compile complete complicate compose compromise compute conceive concentrate conclude
confine confuse congratulate consecrate conserve consolidate constitute consume contemplate continue contribute convince
cooperate coordinate cope create cultivate cure damage dance dare date debate deceive decide declare decline decorate decrease
dedicate define delegate delete deliberate demonstrate deprive derive describe deserve designate desire determine devastate
devote dictate die dine disguise dislike dispose dissolve distribute dive divide dominate donate dose double dye educate
elaborate elevate eliminate emancipate emerge emigrate emphasise emphasize emulate enable encourage endure engage enhance
enlarge enrage ensure entitle erase escape estimate evacuate evade evaluate evolve exaggerate examine excavate exchange excite
exclude excuse execute exercise exhale expire explore expose face facilitate fade fake fascinate figure file fine fire force
frame free frustrate fume gamble generate glance glare glide glue grace grade graduate graze guarantee guide handle hate hesitate
hike hire hope house ignite ignore illuminate illustrate imagine imitate impose improve inaugurate include incorporate increase
indicate induce infiltrate inflate inhale initiate innovate inquire inspire instigate integrate intimidate introduce invade
investigate invite invoke involve irritate isolate issue judge juggle lace legislate liberate license like line live loathe
locate lodge manage manipulate mate measure merge migrate mince moderate motivate move name narrate navigate negotiate nominate
notice nudge nurse oblige observe operate oppose organise organize originate owe parade participate paste pause penetrate
perceive persevere persuade phase pile place plague please pledge plunge populate pose practise practice praise precede prepare
prescribe preserve presume price prize probe produce promise promote pronounce propose prosecute prove provide provoke prune
purge pursue puzzle quote race raise rake range rate realise realize receive recognise recognize reconcile reduce refine refuse
regulate rehearse reinforce reiterate rejoice relate release relieve relocate remove renovate replace require rescue reserve
resolve resonate restore resume retire revere reverse revise revive rinse rotate rule sacrifice salute salvage save scare
schedule score scrape secure segregate seize sense separate serve settle shame shape share shave shove simulate situate slice
smile smoke sneeze snore solve soothe spare speculate sponge squeeze stage stare starve state stimulate store stroke structure
struggle subjugate subscribe substitute suffice summarise suppose surprise survive tackle tame taste tease telephone terminate
tie tile time tire tolerate trace trade translate tremble trouble trudge tune type unite update urge use utilise vacate validate
value venerate vibrate violate vote wade wage waste whine wipe wire wrestle zone
""".split())
_DOUBLE = set("""admit commit compel control equip expel occur omit patrol permit prefer propel rebel refer regret submit
transfer deter""".split())
_NOT_VERB = set("""a an the this that these those my your his her its our their some any no every each of in on at to for
with by from as and or but not never very much many more most thing nothing something anything everything king morning
evening during ceiling string spring wedding building feeling meaning reading""".split())
_SUBJECTS = {"i", "you", "he", "she", "it", "we", "they"}
_AUX = {"to", "will", "would", "shall", "should", "can", "could", "may", "might", "must", "do", "does", "did", "have", "has",
        "had", "am", "is", "are", "was", "were", "be", "been", "being", "not", "never", "always", "often", "also", "just"}
_DETERMINERS = {"a", "an", "the", "my", "your", "his", "her", "its", "our", "their", "this", "that", "these", "those", "of"}
_INTENSIFIERS = {"more", "most", "very", "so", "too", "quite", "rather", "less", "least", "really", "highly", "deeply"}
_MODALS = {"can", "could", "may", "might", "must", "shall", "should", "will", "would", "ought"}
_VOWELS = "aeiou"


def _syllables(w: str) -> int:
    return len(re.findall(r"[aeiouy]+", w))


def _cvc(w: str) -> bool:
    """consonante-vocal-consonante final (stop, plan): dobla la consonante en -ed / -ing."""
    return (len(w) >= 3 and w[-1] not in _VOWELS + "wxy" and w[-2] in _VOWELS and w[-3] not in _VOWELS)


def _doubles(base: str) -> bool:
    return base in _DOUBLE or (_syllables(base) == 1 and _cvc(base))


def _needs_e(stem: str) -> bool:
    if stem + "e" in _E_VERBS or (stem + "e" in IRREGULAR and stem not in IRREGULAR):
        return True
    if re.search(r"(?:[uv]|[^aeiou]c|dg|[bcdfgkptz]l|[rnpl]s|[aeiou]z|[^aeiou]th)$", stem):
        return True
    return _syllables(stem) == 1 and _cvc(stem)       # hop → hope, lik → like (si fuera «hop», sería «hopped»)


def lemma(word: str) -> str:
    """Forma base probable de una forma verbal inglesa."""
    w = word.lower()
    if w in IRREGULAR or w in ("am", "is", "are"):
        return "be" if w in ("am", "is", "are") else w
    if w in _FORM_TO_BASE:
        return _FORM_TO_BASE[w]
    if w in ("has",):
        return "have"
    if w in ("does",):
        return "do"
    if w.endswith("ing") and len(w) > 4:
        stem = w[:-3]
        if stem.endswith("y") and len(stem) <= 3 and stem[:-1] + "ie" in {"die", "lie", "tie", "vie"}:
            return stem[:-1] + "ie"
        if stem in _FORM_TO_BASE or stem in IRREGULAR:
            return _FORM_TO_BASE.get(stem, stem)
        if len(stem) > 2 and stem[-1] == stem[-2] and stem[-1] not in "lsfz":
            return stem[:-1]
        return stem + "e" if _needs_e(stem) else stem
    if w.endswith("ed") and len(w) > 3:
        if w.endswith("ied"):
            return w[:-1] if len(w) <= 4 else w[:-3] + "y"
        if w[:-1].endswith("ee"):
            return w[:-1]
        stem = w[:-2]
        if len(stem) > 2 and stem[-1] == stem[-2] and stem[-1] not in "lsfz":
            return stem[:-1]
        return stem + "e" if _needs_e(stem) else stem
    if w.endswith("s") and len(w) > 3 and not w.endswith("ss"):
        if w.endswith("ies"):
            return w[:-3] + "y"
        if re.search(r"(?:ss|sh|ch|x|z|o)es$", w):
            return w[:-2]
        return w[:-1]
    return w


def forms(base: str) -> dict:
    """base, 3.ª persona, pasado, participio y -ing."""
    b = base.lower()
    if b == "be":
        return {"base": "be", "third": "is", "past": "was/were", "participle": "been", "ing": "being", "irregular": True}
    if b in ("have", "do", "go"):
        third = {"have": "has", "do": "does", "go": "goes"}[b]
    elif re.search(r"(?:s|sh|ch|x|z|o)$", b):
        third = b + "es"
    elif re.search(r"[^aeiou]y$", b):
        third = b[:-1] + "ies"
    else:
        third = b + "s"
    if b.endswith("ie"):
        ing = b[:-2] + "ying"
    elif b.endswith("e") and not b.endswith(("ee", "ye", "oe")) and b != "be":
        ing = b[:-1] + "ing"
    elif _doubles(b):
        ing = b + b[-1] + "ing"
    else:
        ing = b + "ing"
    if b in IRREGULAR:
        past, part = IRREGULAR[b]
        return {"base": b, "third": third, "past": past, "participle": part, "ing": ing, "irregular": True}
    if b.endswith("e"):
        past = b + "d"
    elif re.search(r"[^aeiou]y$", b):
        past = b[:-1] + "ied"
    elif _doubles(b):
        past = b + b[-1] + "ed"
    else:
        past = b + "ed"
    return {"base": b, "third": third, "past": past, "participle": past, "ing": ing, "irregular": False}


def _first(form: str) -> str:
    return form.split("/")[0]


def tenses(f: dict) -> list[dict]:
    """Tiempos principales; cada uno con sus líneas «personas → forma»."""
    b, s, p, pp, ing = f["base"], f["third"], _first(f["past"]), _first(f["participle"]), f["ing"]
    he, rest, allp = "he/she/it", "I/you/we/they", "I/you/he/she/it/we/they"
    if b == "be":
        pres = [["I", "am"], ["he/she/it", "is"], ["you/we/they", "are"]]
        past = [["I/he/she/it", "was"], ["you/we/they", "were"]]
    else:
        pres = [[rest, b], [he, s]]
        past = [[allp, p]]
    return [
        {"group": "Presente", "en": "Present simple", "es": "presente simple", "lines": pres},
        {"group": "Presente", "en": "Present continuous", "es": "presente continuo",
         "lines": [["I", "am " + ing], [he, "is " + ing], ["you/we/they", "are " + ing]]},
        {"group": "Presente", "en": "Present perfect", "es": "presente perfecto", "lines": [[rest, "have " + pp], [he, "has " + pp]]},
        {"group": "Presente", "en": "Present perfect continuous", "es": "presente perfecto continuo",
         "lines": [[rest, "have been " + ing], [he, "has been " + ing]]},
        {"group": "Pasado", "en": "Past simple", "es": "pasado simple", "lines": past},
        {"group": "Pasado", "en": "Past continuous", "es": "pasado continuo",
         "lines": [["I/he/she/it", "was " + ing], ["you/we/they", "were " + ing]]},
        {"group": "Pasado", "en": "Past perfect", "es": "pasado perfecto", "lines": [[allp, "had " + pp]]},
        {"group": "Pasado", "en": "Past perfect continuous", "es": "pasado perfecto continuo", "lines": [[allp, "had been " + ing]]},
        {"group": "Futuro", "en": "Future simple", "es": "futuro simple", "lines": [[allp, "will " + b]]},
        {"group": "Futuro", "en": "Future continuous", "es": "futuro continuo", "lines": [[allp, "will be " + ing]]},
        {"group": "Futuro", "en": "Future perfect", "es": "futuro perfecto", "lines": [[allp, "will have " + pp]]},
        {"group": "Futuro", "en": "Future perfect continuous", "es": "futuro perfecto continuo", "lines": [[allp, "will have been " + ing]]},
        {"group": "Condicional", "en": "Conditional", "es": "condicional", "lines": [[allp, "would " + b]]},
        {"group": "Condicional", "en": "Conditional perfect", "es": "condicional perfecto", "lines": [[allp, "would have " + pp]]},
    ]


_WORD = re.compile(r"[A-Za-z]+(?:'[a-z]+)?")


def conjugation(selection: str, context: str = "", marked: bool = False) -> dict | None:
    """Conjugación del verbo de una selección corta (hasta 4 palabras), o None si no hay evidencia de un verbo.

    Evidencia: es una forma irregular, termina en -ed / -ing, la precede un sujeto, «to», un auxiliar o un modal
    (dentro de la selección o justo antes en el texto), o las marcas del lector ya la señalaron como verbo (marked).
    """
    words = _WORD.findall(selection)
    if not words or len(words) > 4:
        return None
    before, sentence_start = "", True
    if context and selection in context:
        head = context[: context.index(selection)]
        prev = _WORD.findall(head)
        before = prev[-1].lower() if prev else ""
        sentence_start = not head.strip() or bool(re.search(r"[.!?:;\"“”‘’(]\s*$", head))
    for k, tok in enumerate(words):
        t = tok.lower()
        if t in _NOT_VERB or t in _SUBJECTS or t in _MODALS:
            continue
        if t in _AUX - {"have", "has", "had", "do", "does", "did", "am", "is", "are", "was", "were", "be", "been", "being"}:
            continue
        prev = words[k - 1].lower() if k else before
        if tok[0].isupper() and not (k == 0 and sentence_start):
            continue                                   # nombre propio: «Viking», «Baldwin»
        if prev in _DETERMINERS or prev in _INTENSIFIERS:
            continue                                   # «the walk» (sustantivo), «more nuanced» (adjetivo)
        if t in ("am", "is", "are", "was", "were", "been", "being", "has", "had", "have", "do", "does", "did") and k + 1 < len(words):
            continue                                   # auxiliar seguido del verbo principal: se conjuga el principal
        evidence = (marked or t in _FORM_TO_BASE or t in IRREGULAR or t in ("am", "is", "are")
                    or prev in _SUBJECTS or prev in _AUX or prev in _MODALS
                    or (t.endswith("ed") and len(t) > 4) or (t.endswith("ing") and len(t) > 5))
        if not evidence:
            continue
        base = lemma(t)
        f = forms(base)
        if base in IRREGULAR or base == "be":
            alt = {"past": f["past"], "participle": f["participle"]}
        else:
            alt = None
        return {"found": tok, "base": base, "forms": f, "irregular_forms": alt, "tenses": tenses(f)}
    return None
