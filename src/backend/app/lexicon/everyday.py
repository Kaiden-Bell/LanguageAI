"""Everyday words that are also verb forms: "tarde" is late or afternoon, hardly ever a form of tardar.

The verb tables can't tell, and the dictionary lists both readings, so the likelier one is written down here.
Words that lean towards the verb ("espera", "falta", "cuesta") are left out on purpose.
"""

# The verb is rare: read as the word itself, except straight after a pronoun ("me casa").
_FEMININE = """
cosa casa idea parte calle tarde comida lista copa mesa fruta sombra sopa tienda vista rueda obra oferta regla
sala sierra tinta vela moneda pasta pena pila raya tabla talla tapa uña fuerza alarma beca mina palma historia
amiga crema dieta escuela esquina estrella ficha oreja pista saliva sangre broma curva escala escoba huelga huella
lata leche meta mosca prenda rima seda teja tumba vaca valla factura multa mano
""".split()
_MASCULINE = """
nombre libro viaje baile tema corte cierre cruce enlace transporte soporte rescate roce toque postre diente
escape precio sueldo centro cepillo dato destino cargo hilo motivo muro negocio objeto pelo piso punto reino
relato remedio resto reto retraso retrato río ritmo rollo sitio trozo turno verso verano vicio campo cuadro huevo
proyecto pueblo secreto silencio taco techo truco velo marco inicio premio
""".split()
_OTHER = """
nada cerca apenas fuera frío fría frías lleno limpio seco seca secas largo larga largas junto junta juntas listo
contento contenta contentas harto harta hartas libre libres activo sano corto suelto tranquilo medio media encima uno
alegre alegres completo correcto entero estrecho fino grave graves justo presente quieto salvo vacío doble dobles
amargo ancho calvo maduro mudo tibio enfermo
""".split()

# Both readings are common: the word itself when it stands alone or where a noun would, otherwise the verb.
_FEMININE_TOO = """
pregunta compra cuenta ayuda cena marca pelea cocina ducha lucha nota prueba visita marcha mezcla muestra pesca pausa
reserva carga caza cita cura duda entrega firma mancha plancha queja renta sospecha suma planta danza demanda flecha
charla copia culpa burla vacuna receta merienda trenza forma causa
""".split()
_MASCULINE_TOO = """
trabajo juego beso abrazo camino cuento cambio regalo canto desayuno almuerzo desarrollo dibujo encuentro estudio
gasto grito gusto intento paseo peso pago saludo sueño trato uso vuelo vino cobro comienzo contacto descanso deseo
despacho disparo empleo engaño ensayo esfuerzo fallo fracaso freno giro invento mando odio olvido recibo recuerdo
reflejo reparto rezo robo salto saldo tiro voto abrigo acuerdo aumento aviso ayuno baño brillo castigo intercambio
progreso refresco respeto respiro suelo traje estado mercado partido pedido pescado tejido vestido pecado cuidado
""".split()
_OTHER_TOO = ["sal", "ganas", "limpia", "limpias", "corta", "cortas", "llena", "llenas"]


def _with_plurals(words: list[str]) -> frozenset[str]:
    return frozenset(words) | {f"{w}s" for w in words}


_FEMININE_ALL = _with_plurals(_FEMININE + _FEMININE_TOO) | {"sal"}
_MASCULINE_ALL = _with_plurals(_MASCULINE + _MASCULINE_TOO)
RARELY_VERB = _with_plurals(_FEMININE + _MASCULINE) | frozenset(_OTHER)
OFTEN_VERB = _with_plurals(_FEMININE_TOO + _MASCULINE_TOO) | frozenset(_OTHER_TOO)

_PRONOUNS = frozenset("yo tú vos él ella usted nosotros nosotras vosotros vosotras ellos ellas ustedes "
                      "me te se lo nos os le les la los las".split())
# "se la compra", "él la ayuda": after one of these, "la" is somebody or something, not "the".
_BEFORE_AN_OBJECT = frozenset("yo tú vos él ella usted nosotros nosotras vosotros vosotras ellos ellas ustedes "
                              "me te se nos os".split())
# "quiero que viaje", "cuando corte": what follows is a verb if it can be a subjunctive.
_BEFORE_A_SUBJUNCTIVE = frozenset("que ojalá cuando aunque quien".split())
_BEFORE_A_NOUN = frozenset("a con de desde durante en entre hacia hasta para por sin sobre tras contra "
                           "otro otra otros otras mucho mucha muchos muchas poco poca pocos pocas algún alguna "
                           "algunos algunas ningún ninguna cada buen buena buenos buenas mal mala gran primer "
                           "primera más tanto tanta hay tengo tienes tiene tenemos tienen tener".split())


def _article_fits(article: str, word: str) -> bool:
    """"la pregunta" is the question; "la abrazo" is "I hug her"."""
    plural = word.endswith("s")
    if article == "los":
        return plural and word in _MASCULINE_ALL
    masculine = word in _MASCULINE_ALL or (word.removesuffix("s").endswith("o") and word not in _FEMININE_ALL)
    return article in ("la", "las") and plural == (article == "las") and not masculine


def is_not_the_verb(word: str, before: list[str], in_phrase: bool, subjunctive: bool) -> bool:
    """Whether a word that could be a verb form is the noun, adjective or adverb of the same spelling here."""
    if word not in RARELY_VERB and word not in OFTEN_VERB:
        return False
    previous = before[-1] if before else None
    if not in_phrase:
        return True
    if _article_fits(previous or "", word):
        return before[-2:-1] == [] or before[-2] not in _BEFORE_AN_OBJECT
    if subjunctive and previous in _BEFORE_A_SUBJUNCTIVE:
        return False
    if word == "fuera" and previous in ("si", "como", "no"):
        return False  # "si fuera", "si no fuera por ti": if I were, if it weren't for you
    if previous in _PRONOUNS:
        return previous == "lo" and word in _OTHER  # "lo justo"
    return word in RARELY_VERB or previous in _BEFORE_A_NOUN
