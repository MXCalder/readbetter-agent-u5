import pytest

from readbetter.conjugate import conjugation, forms, lemma


@pytest.mark.parametrize("word,base", [
    ("walks", "walk"), ("walked", "walk"), ("walking", "walk"), ("hoped", "hope"), ("hopped", "hop"), ("stopped", "stop"),
    ("decided", "decide"), ("created", "create"), ("defeated", "defeat"), ("tried", "try"), ("died", "die"), ("dying", "die"),
    ("making", "make"), ("running", "run"), ("fled", "flee"), ("besought", "beseech"), ("watches", "watch"), ("goes", "go"),
    ("visited", "visit"), ("agreed", "agree"), ("changed", "change"), ("belonged", "belong"), ("handled", "handle"),
    ("raised", "raise"), ("focused", "focus"), ("called", "call"), ("carried", "carry"), ("preferred", "prefer"),
])
def test_forma_base(word, base):
    assert lemma(word) == base


def test_formas_principales():
    assert [forms("walk")[k] for k in ("third", "past", "participle", "ing")] == ["walks", "walked", "walked", "walking"]
    assert [forms("stop")[k] for k in ("past", "ing")] == ["stopped", "stopping"]
    assert [forms("try")[k] for k in ("third", "past")] == ["tries", "tried"]
    assert forms("flee")["past"] == "fled" and forms("flee")["irregular"]
    assert forms("beseech")["past"] == "besought/beseeched"


def test_tabla_por_personas():
    t = {x["es"]: x["lines"] for x in conjugation("she walks")["tenses"]}
    assert t["presente simple"] == [["I/you/we/they", "walk"], ["he/she/it", "walks"]]
    assert t["presente perfecto"] == [["I/you/we/they", "have walked"], ["he/she/it", "has walked"]]
    assert t["pasado continuo"] == [["I/he/she/it", "was walking"], ["you/we/they", "were walking"]]
    assert len(t) == 14


@pytest.mark.parametrize("sel,ctx,base", [
    ("beseech", "Fight, I beseech you, for the salvation of your souls!", "beseech"),   # sujeto antes
    ("As he slept", "", "sleep"),                                                        # irregular dentro de la frase
    ("was washed", "sailors were washed from the decks", "wash"),                        # auxiliar + verbo principal
    ("Walking", "Walking home, he", "walk"),                                             # mayúscula al inicio de oración
])
def test_detecta_el_verbo(sel, ctx, base):
    assert conjugation(sel, ctx)["base"] == base


@pytest.mark.parametrize("sel,ctx", [
    ("walk", "He took a long walk"),                 # sustantivo tras artículo
    ("Viking raiders", "to buy off Viking raiders"), # nombre propio
    ("nuanced", "a more nuanced story"),             # adjetivo
    ("the crowd", ""),
    ("The crowd on the shore watched helplessly", ""),  # más de 4 palabras: sin tabla
])
def test_sin_tabla_si_no_es_verbo(sel, ctx):
    assert conjugation(sel, ctx) is None
