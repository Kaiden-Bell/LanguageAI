"""Everyday words that are also verb forms: "tarde" is late or afternoon, hardly ever a form of tardar.

The verb tables can't tell, and the dictionary lists both readings, so the likelier one is written down here.
Words that lean towards the verb ("espera", "falta", "cuesta") are left out on purpose.
"""

# Nobody uses the verb (asir, ademar, papar): never read as one.
NEVER_VERB = frozenset("""
así además arriba abajo jamás ojalá incluso papá papás mamá mamás bebé bebés sed revés escándalo tomate
veces meses pies flores redes olas mentes colores doctores animales papeles muebles fines tales finales generales oficiales criminales
comerciales culturales legales morales federales fundamentales industriales centrales españoles española españolas azules
""".split())

# The verb is rare: read as the word itself, except straight after a pronoun ("me casa").
_FEMININE = """
cosa casa idea parte calle tarde comida lista copa mesa fruta sombra sopa tienda vista rueda obra oferta regla
sala sierra tinta vela moneda pasta pena pila raya tabla talla tapa uña fuerza alarma beca mina palma historia
amiga crema dieta escuela esquina estrella ficha oreja pista saliva sangre broma curva escala escoba huelga huella
lata leche meta mosca prenda rima seda teja tumba vaca valla factura multa mano
agua chica hermana novia esposa arma noticia base libertad diferencia droga justicia serie esperanza prensa presencia
cultura fecha distancia batalla bala medicina estructura revista evidencia conciencia industria circunstancia
fotografía cinta agencia novela aventura espada conferencia dificultad masa amistad influencia libra cifra ruta punta
desgracia hierba arena licencia torre maravilla alerta ronda barra capa sentencia tasa sustancia facultad residencia
potencia bota corona reina bruja envidia orina banca secretaría intimidad garantía sede feria flota disciplina comisaría custodia barba patrulla escritura ruina alfombra orquesta
orilla angustia encuesta misa cuadra araña cosecha rabia maniobra etiqueta autopsia señal gafa clave
""".split()
_MASCULINE = """
nombre libro viaje baile tema corte cierre cruce enlace transporte soporte rescate roce toque postre diente
escape precio sueldo centro cepillo dato destino cargo hilo motivo muro negocio objeto pelo piso punto reino
relato remedio resto reto retraso retrato río ritmo rollo sitio trozo turno verso verano vicio campo cuadro huevo
proyecto pueblo secreto silencio taco techo truco velo marco inicio premio
amigo chico hermano novio esposo caso minuto equipo sistema servicio asunto embargo programa principio cuarto marido
proceso espacio asesino daño banco objetivo respecto accidente ataque informe peligro oro radio matrimonio modelo estilo
detalle grado documento asiento discurso archivo rayo pecho ambiente anillo beneficio alimento agujero deporte primo
piloto concierto comercio aceite instrumento signo gesto uniforme incendio bote oso gallo cheque lío alcance concurso
templo saco torno impacto argumento avance hierro experimento chiste expediente divorcio parlamento testimonio monte
medicamento grano ciclo rumbo salario fruto impulso lujo apellido pacto casco secuestro arco aliento torneo entorno
oficio pico pulso incremento pasaporte obispo boleto acero macho decreto promedio escudo reporte vidrio auxilio
privilegio embarazo protocolo sello otoño entusiasmo lazo hechizo choque hoyo bicho alivio perfume afecto desfile
mayo importe borde parto coro duelo resumen prestigio juramento comando certificado comunicado costado socorro
fragmento enfoque ajuste barro tronco timbre ajo tiroteo reglamento domicilio agosto
abogado soldado diputado cuñado impuesto significado
""".split()
# Plurals that are also "that you ..." of a verb in daily use: "las funciones", but "espero que funciones".
_FEMININE_ES = """
luces razones relaciones condiciones acciones ocasiones funciones emociones posiciones cuestiones soluciones lesiones
estaciones sesiones reacciones presiones señales
""".split()
_MASCULINE_ES = "valores niveles intereses pares".split()
_EITHER_ES = frozenset("mejores iguales".split())  # los mejores, las mejores
_OTHER = """
adelante enfrente
nada cerca apenas fuera frío fría frías lleno limpio seco seca secas largo larga largas junto junta juntas listo
contento contenta contentas harto harta hartas libre libres activo sano corto suelto tranquilo medio media encima uno
alegre alegres completo correcto entero estrecho fino grave graves justo presente quieto salvo vacío doble dobles
amargo ancho calvo maduro mudo tibio enfermo
segundo segunda serio seria duro lindo linda caliente calientes antiguo antigua falso falsa desnudo desnuda positivo
positiva ciego ciega preciso precisa honesto honesta firme firmes reciente recientes profundo profunda cristiano cristiana
chino china amarillo amarilla extremo extrema obvio obvia sincero sincera violento violenta molesto fijo fija
romano romana tranquila tranquilas completa completas entera enteras activa activas secreta secretas justa justas
falsas antiguas duras lindas serias vacía vacías concreto concreta frecuente frecuentes oculto oculta vago vaga latino latina atento atenta tenso tensa tinto
""".split()

# Both readings are common: the word itself when it stands alone or where a noun would, otherwise the verb.
_FEMININE_TOO = """
pregunta compra cuenta ayuda cena marca pelea cocina ducha lucha nota prueba visita marcha mezcla muestra pesca pausa
reserva carga caza cita cura duda entrega firma mancha plancha queja renta sospecha suma planta danza demanda flecha
charla copia culpa burla vacuna receta merienda trenza forma causa
figura calma amenaza entrevista apuesta reforma gira excusa denuncia protesta consulta mejora condena derrota tortura
renuncia conquista recompensa promesa guía captura
""".split()
_MASCULINE_TOO = """
trabajo juego beso abrazo camino cuento cambio regalo canto desayuno almuerzo desarrollo dibujo encuentro estudio
gasto grito gusto intento paseo peso pago saludo sueño trato uso vuelo vino cobro comienzo contacto descanso deseo
despacho disparo empleo engaño ensayo esfuerzo fallo fracaso freno giro invento mando odio olvido recibo recuerdo
reflejo reparto rezo robo salto saldo tiro voto abrigo acuerdo aumento aviso ayuno baño brillo castigo intercambio
progreso refresco respeto respiro suelo traje estado mercado partido pedido pescado tejido vestido pecado cuidado
apoyo registro contrato curso trago ingreso anuncio combate diseño debate triunfo encargo desafío arresto refugio
arreglo asalto encanto logro paro cultivo abuso retiro ahorro refuerzo envío rechazo consuelo sentido contenido
bloqueo respaldo asilo abandono retorno
""".split()
_OTHER_TOO = ["sal", "ganas", "limpia", "limpias", "corta", "cortas", "llena", "llenas", "dura", "molesta"]


def _with_plurals(words: list[str]) -> frozenset[str]:
    return frozenset(words) | {f"{w}s" for w in words}


_FEMININE_ALL = _with_plurals(_FEMININE + _FEMININE_TOO) | {"sal"} | frozenset(_FEMININE_ES)
_MASCULINE_ALL = _with_plurals(_MASCULINE + _MASCULINE_TOO) | frozenset(_MASCULINE_ES)
RARELY_VERB = (_with_plurals(_FEMININE + _MASCULINE) | frozenset(_OTHER + _FEMININE_ES + _MASCULINE_ES) | _EITHER_ES)
# After a noun these describe it: "vino tinto". Left out: words that go with a verb too ("trabajo duro", "vino solo").
_DESCRIBES = frozenset("tinto blanco rosado negro rojo verde azul amarillo dulce seco corto largo nuevo viejo antiguo "
                       "pequeño grande mexicano español famoso favorito típico".split())
_DESCRIBES |= frozenset(w[:-1] + "a" for w in _DESCRIBES if w.endswith("o")) | {"española"}
_DESCRIBES |= frozenset(f"{w}s" for w in _DESCRIBES if w[-1] in "aeo") | {"azules", "españoles"}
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

_HAVE = frozenset("he has ha hemos habéis han había habías habíamos habíais habían haya hayas hayamos hayáis hayan habré "
                  "habrás habrá habremos habrán habría habrías habríamos habrían hubiera hubieras hubiéramos hubieran".split())
# "completa la frase", "arma un plan": a noun or adjective isn't followed by one of these, unless it says when.
_BEFORE_ITS_OBJECT = frozenset("el la los las un una unos unas mi mis tu tus su sus".split())
DAYS = frozenset("lunes martes miércoles jueves viernes sábado sábados domingo domingos semana mes año verano invierno "
                 "otoño primavera mañana tarde noche fin día".split())
# "cerca la casa", "tranquilo, mi amor", "comida una vez al día"
_ADVERBS = frozenset("nada cerca apenas fuera medio encima salvo adelante enfrente tarde uno justo juntas quieto tranquilo "
                     "tranquila comida".split())
_VERB_BEFORE = {"luces": frozenset("bien mal muy tan como".split()), "informe": frozenset("a".split()),
                "firme": frozenset("aquí acá ahí".split())}
_IS = frozenset("""ser es son soy eres somos era eran fue fueron será serán sería sea sean estar está están estoy estás estamos
estaba estaban estuvo estuvieron estará esté estén sigue siguen seguía queda quedan quedó quedaron parece parecen parecía
""".split())
# "está listo el café", "qué linda la casa", "forma parte mi hermano": the subject comes last.
_BEFORE_A_DESCRIPTION = _IS | frozenset("""qué muy tan más como todo toda todos todas cualquier dos tres cuatro cinco seis siete
ocho nueve diez varios varias da dan dio forma forman formaba""".split())


def _takes_an_object(word: str, before: list[str], after: list[str]) -> bool:
    if after and after[0] in _VERB_BEFORE.get(word, ()):
        return True
    if before and before[-1] in _BEFORE_A_DESCRIPTION:
        return False
    if after and after[0] in ("esto", "eso"):
        return word not in _ADVERBS
    return (after[1:2] != [] and after[0] in _BEFORE_ITS_OBJECT and after[1] not in DAYS and word not in _ADVERBS
            and before[-1:] != ["lo"])


def _article_fits(article: str, word: str) -> bool:
    """"la pregunta" is the question; "la abrazo" is "I hug her"."""
    plural = word.endswith("s")
    if word in _EITHER_ES:
        return article in ("los", "las")
    if article == "los":
        return plural and word in _MASCULINE_ALL
    masculine = word in _MASCULINE_ALL or (word.removesuffix("s").endswith("o") and word not in _FEMININE_ALL)
    return article in ("la", "las") and plural == (article == "las") and not masculine


def _described(word: str, after: list[str]) -> bool:
    """"vino tinto" is wine; "vino tarde" and "compra nueva ropa" are not about a noun."""
    if len(after) != 1 or after[0] not in _DESCRIBES or word.endswith("s") != after[0].endswith("s"):
        return False
    ending = after[0].removesuffix("s")[-1]
    return ending not in "ao" or (ending == "o") == (word in _MASCULINE_ALL)


def is_not_the_verb(word: str, before: list[str], after: list[str], in_phrase: bool, tenses: set[str]) -> bool:
    """Whether a word that could be a verb form is the noun, adjective or adverb of the same spelling here.
    The tenses are those the verb form could be."""
    if word not in RARELY_VERB and word not in OFTEN_VERB:
        return False
    previous = before[-1] if before else None
    if not in_phrase:
        return True
    if _article_fits(previous or "", word):
        return before[-2:-1] == [] or before[-2] not in _BEFORE_AN_OBJECT
    if "part" in tenses and previous in _HAVE:
        return False  # "ha significado mucho"
    if "subj_pres" in tenses or "subj_impf" in tenses:
        if previous in _BEFORE_A_SUBJUNCTIVE or (
                previous == "no" and (word not in _OTHER or word in ("adelante", "enfrente"))):
            return False  # "no pares"
    if word == "fuera" and previous in ("si", "como", "no"):
        return False  # "si fuera", "si no fuera por ti": if I were, if it weren't for you
    if previous in _PRONOUNS:
        return previous == "lo" and word in _OTHER  # "lo justo"
    if previous in _BEFORE_A_NOUN or previous in _IS or previous in ("muy", "tan") or _described(word, after):
        return True
    return word in RARELY_VERB and not _takes_an_object(word, before, after)
