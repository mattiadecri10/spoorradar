"""Vaste gegevens voor de pagina over geld terug bij vertraging.

De regels komen van de vervoerders zelf en veranderen af en toe. Pas bij een wijziging ook CHECKED aan,
zodat de pagina eerlijk toont wanneer de regels voor het laatst zijn nagelopen.
"""

from __future__ import annotations

# De dag waarop de regels voor het laatst met de bronnen zijn vergeleken.
CHECKED = "2026-12-02"

# (product, vergoeding bij 30 tot 59 minuten, vergoeding vanaf 60 minuten), per taal.
NS_AMOUNTS: dict[str, tuple[tuple[str, str, str], ...]] = {
    "nl": (
        ("Enkele reis, reizen op saldo, kortingsabonnement, Traject Vrij, NS-Business Card",
         "de helft van de ritprijs", "de hele ritprijs"),
        ("Dagretour of dagkaart", "een kwart van de prijs", "de helft van de prijs"),
        ("Weekend Vrij", "1/12 van het maandbedrag", "1/6 van het maandbedrag"),
        ("Dal Vrij", "1/36 van het maandbedrag", "1/18 van het maandbedrag"),
        ("Altijd Vrij", "1/42 van het maandbedrag", "1/21 van het maandbedrag"),
        ("Studentenreisproduct", "€ 2,32", "€ 4,64"),
        ("Keuzedag 60+", "geen vergoeding", "€ 3,50"),
    ),
    "en": (
        ("Single ticket, travel on balance, discount subscription, Traject Vrij, NS-Business Card",
         "half the fare", "the full fare"),
        ("Day return or day ticket", "a quarter of the price", "half the price"),
        ("Weekend Vrij", "1/12 of the monthly amount", "1/6 of the monthly amount"),
        ("Dal Vrij", "1/36 of the monthly amount", "1/18 of the monthly amount"),
        ("Altijd Vrij", "1/42 of the monthly amount", "1/21 of the monthly amount"),
        ("Student travel product", "€2.32", "€4.64"),
        ("Keuzedag 60+", "no compensation", "€3.50"),
    ),
}

# Vragen en antwoorden: dezelfde tekst staat zichtbaar op de pagina en in de gestructureerde gegevens.
FAQ: dict[str, tuple[tuple[str, str], ...]] = {
    "nl": (
        ("Vanaf hoeveel minuten vertraging krijg ik geld terug?",
         ("Bij NS vanaf 30 minuten: je komt 30 minuten of later dan gepland aan op het eindstation van je reis. "
         "Op de Intercity direct en de intercity Den Haag–Eindhoven via Breda geldt een grens van 15 minuten.")),
        ("Hoeveel geld krijg ik terug?",
         ("Met een enkele reis of reizen op saldo bij NS krijg je de helft van de ritprijs terug bij 30 tot 59 minuten "
         "vertraging en de hele ritprijs vanaf 60 minuten. Bij een dagretour is dat een kwart en de helft. "
         "NS keert alleen uit als de vergoeding minstens € 2,30 is.")),
        ("Tot wanneer kan ik geld terugvragen?",
         ("NS moet je aanvraag binnen drie maanden hebben ontvangen, gerekend vanaf de dag na de vertraging. "
         "Arriva, Keolis, RRReis en Breng noemen dezelfde termijn van drie maanden.")),
        ("Krijg ik geld terug bij werkzaamheden of een staking?",
         ("Niet als de langere reistijd minstens een dag voor je reis was aangekondigd, zoals bij geplande "
         "werkzaamheden. Bij overmacht keren vervoerders ook niet uit; de voorwaarden van NS noemen een staking, "
         "uitzonderlijk weer en een landelijke stroomstoring als voorbeelden.")),
    ),
    "en": (
        ("After how many minutes of delay do I get money back?",
         ("With NS from 30 minutes: you arrive at the destination station of your journey 30 minutes or more later "
         "than planned. On the Intercity direct and the Den Haag–Eindhoven intercity via Breda the threshold is "
         "15 minutes.")),
        ("How much money do I get back?",
         ("With a single ticket or travel on balance, NS refunds half the fare for a delay of 30 to 59 minutes and the "
         "full fare from 60 minutes. For a day return that is a quarter and a half. NS only pays out if the "
         "compensation is at least €2.30.")),
        ("Until when can I claim?",
         ("NS must receive your claim within three months, counted from the day after the delay. Arriva, Keolis, "
         "RRReis and Breng state the same three-month period.")),
        ("Do I get money back for engineering works or a strike?",
         ("Not if the longer journey time was announced at least one day before you travelled, as with planned "
         "engineering works. Operators also do not pay out in case of force majeure; the NS conditions name a strike, "
         "exceptional weather and a nationwide power failure as examples.")),
    ),
}


def faq_node(lang: str) -> dict:
    """De vragen en antwoorden als schema.org-gegevens."""
    return {
        "@type": "FAQPage",
        "mainEntity": [{"@type": "Question", "name": question,
                        "acceptedAnswer": {"@type": "Answer", "text": answer}} for question, answer in FAQ[lang]],
    }
