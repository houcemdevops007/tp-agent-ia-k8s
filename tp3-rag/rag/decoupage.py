"""Découper un document Markdown en morceaux qui suivent ses sections."""
import hashlib
import re
from dataclasses import dataclass

from rag import config


@dataclass
class Morceau:
    source: str
    titre: str
    section: str
    contenu: str

    @property
    def empreinte(self) -> str:
        return hashlib.sha256(f"{self.source}|{self.section}|{self.contenu}".encode()).hexdigest()

    def texte_a_vectoriser(self) -> str:
        # le titre et la section donnent le contexte : « Correction » seul ne veut rien dire
        return f"{self.titre}\n{self.section}\n{self.contenu}"


def decouper(source: str, texte: str, taille_max: int = config.TAILLE_MAX_MORCEAU) -> list[Morceau]:
    """Un morceau par section « ## ». Une section trop longue est coupée entre deux paragraphes."""
    titre = next((l[2:].strip() for l in texte.splitlines() if l.startswith("# ")), source)
    morceaux = []
    for bloc in re.split(r"^## ", texte, flags=re.M)[1:]:
        section, _, corps = bloc.partition("\n")
        paragraphes, courant = [p.strip() for p in corps.split("\n\n") if p.strip()], ""
        for p in paragraphes:
            if courant and len(courant) + len(p) > taille_max:
                morceaux.append(Morceau(source, titre, section.strip(), courant))
                courant = ""
            courant = f"{courant}\n\n{p}".strip()
        if courant:
            morceaux.append(Morceau(source, titre, section.strip(), courant))
    return morceaux
