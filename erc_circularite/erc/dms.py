"""Tableau DMS : une page pour la revue quotidienne et pour la direction.

    python -m erc.dms --classeurs DOSSIER [--reglages reglages.json] [--langue fr|en] [--site "Nom du site"] [--sortie fichier.html]

Lit les classeurs produits par l'analyse du site :
  « composants jetés »   feuilles Par composant, Bacs, Categories_bacs, et Collectes pour la tendance des pesées ;
  « aide à la décision » feuilles Potentiel_par_voie, Fiabilite, Lisez_moi (facultatif) ;
et, si elle existe, la base de connaissance du dossier (validations, fiabilité apprise des sources).

Il écrit une page autonome, lisible hors ligne, sans rien envoyer nulle part. Trois natures de chiffres y sont
toujours distinguées :

  mesuré     lu dans les données du site ;
  estimé     calculé avec des hypothèses que l'on modifie dans la page (scénario) : jamais présenté comme un résultat ;
  à obtenir  connu de personne pour l'instant. C'est la liste des savoirs à capturer auprès des experts.

Rien de nominatif n'est écrit dans ce module : le nom du site, l'ambition, les étapes de déploiement et les demandes se
lisent dans un fichier de réglages qui reste sur le poste (clés : site, perimetre, langue, ambition, etapes, demandes).
Les lignes « TOTAL » des classeurs sont écartées : les compter doublerait tous les totaux.

La page s'écrit en français ou en anglais (--langue). Les textes de l'interface sont dans le gabarit ; ceux qui viennent
d'ici (hypothèses, matières, savoirs, étapes par défaut) se traduisent par le dictionnaire ANGLAIS. Les libellés des
classeurs (catégories, descriptions, ateliers) restent tels qu'ils sont.
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from . import risques
from .outil import json_integre

GABARIT = Path(__file__).with_name("dms_gabarit.html")
LANGUES = ("fr", "en")
MARQUE = "__ERC_DMS_DONNEES__"
NOM_PAGE = "ERC_DMS.html"

# Matières repérées dans la colonne « Matériaux » d'une catégorie (présence, pas teneur). Le statut vient de la liste UE
# de erc.risques (règlement (UE) 2024/1252), à re-vérifier contre le texte publié avant diffusion.
MATIERES = [("cuivre", r"\bCu\b|cuivre|laiton", "cuivre"), ("aluminium", r"\bAl\b|alumin", "bauxite/alumine/aluminium"),
            ("terres rares (aimants)", r"NdFeB|aimant", "terres rares légères"), ("tantale", r"\bTa\b|tantal", "tantale"),
            ("platinoïdes (palladium)", r"\bPd\b|\bPt\b|pallad", "platinoïdes (PGM)"), ("nickel (inox)", r"inox|nickel|\bNi\b", "nickel")]
PRECIEUX = r"\bAu\b|\bAg\b|\bor\b|argent"
# Concentration de l'offre mondiale : seulement ce qui a été lu (extraits de recherche, décembre 2026), à vérifier à la
# source avant diffusion. Une matière absente d'ici s'affiche « à obtenir » : rien n'est supposé.
DEPENDANCES = {"terres rares (aimants)": "Chine : environ 85 % du raffinage mondial",
               "aluminium": "Chine : environ 56 % de l'aluminium transformé dans le monde",
               "nickel (inox)": "Chine : environ 65 % du raffinage mondial"}

# Qui détient chaque savoir manquant : c'est à ces personnes que la question est posée, et leur réponse est gardée.
DETENTEURS = {"procédure de test": "réparateurs", "coût de réparation": "atelier, finance", "fiabilité": "ingénieurs terrain, qualité",
              "valeur d'une pièce réutilisée": "finance, supply chain", "prix recycleur": "recycleur, EHS", "poids": "atelier (pesée)",
              "MMICV": "finance", "présence dans les FRU rebutées": "réparateurs (audit de démontage)"}

# Hypothèses du scénario : valeurs de départ INDICATIVES, toutes modifiables dans la page. Chacune dit d'où elle vient.
HYPOTHESES = {
    "change": {"libelle": "1 USD en euros", "valeur": 0.92, "pas": 0.01, "min": 0.5, "max": 1.5, "source": "à ajuster au cours du jour"},
    "part_reemploi": {"libelle": "Part des pièces électroniques réemployées après test", "valeur": 0.10, "pas": 0.01, "min": 0, "max": 1, "pourcent": True,
                      "source": "inconnue tant qu'aucun audit de démontage n'est fait : c'est le premier savoir à mesurer"},
    "valeur_reemploi": {"libelle": "Valeur d'une pièce réemployée, en part de son coût standard", "valeur": 0.50, "pas": 0.05, "min": 0, "max": 1, "pourcent": True,
                        "source": "à valider avec la finance ; le coût standard n'est pas une valeur de réemploi"},
    "part_reparation": {"libelle": "Part des pièces électroniques réparées puis reposées", "valeur": 0.10, "pas": 0.01, "min": 0, "max": 1, "pourcent": True,
                        "source": "inconnue tant qu'aucun essai de réparation n'est fait : à mesurer"},
    "valeur_reparation": {"libelle": "Prix d'une pièce réparée, en part de son coût standard (MMICV)", "valeur": 1.0, "pas": 0.05, "min": 0, "max": 1, "pourcent": True,
                          "source": "hypothèse retenue : le MMICV ; le coût de la réparation elle-même reste à obtenir"},
    "part_triee": {"libelle": "Part de la masse effectivement triée", "valeur": 0.80, "pas": 0.05, "min": 0, "max": 1, "pourcent": True, "source": "à mesurer en atelier"},
    "prix_cartes": {"libelle": "Prix recycleur des cartes électroniques (€/kg)", "valeur": 2.0, "pas": 0.1, "min": 0, "max": 20, "source": "indicatif ; à remplacer par les devis des recycleurs"},
    "prix_cables": {"libelle": "Prix recycleur des câbles (€/kg)", "valeur": 1.5, "pas": 0.1, "min": 0, "max": 10, "source": "indicatif ; à remplacer par les devis"},
    "prix_autres": {"libelle": "Prix recycleur des autres équipements électriques (€/kg)", "valeur": 0.3, "pas": 0.05, "min": 0, "max": 5, "source": "indicatif ; à remplacer par les devis"},
    "prix_metaux": {"libelle": "Prix recycleur des métaux (€/kg)", "valeur": 0.2, "pas": 0.05, "min": 0, "max": 5, "source": "indicatif ; à remplacer par les devis"},
    "co2_recyclage_deee": {"libelle": "CO₂ évité par kg d'équipement électrique recyclé (kg CO₂e)", "valeur": 0.9, "pas": 0.1, "min": 0, "max": 5,
                           "source": "ordre de grandeur : petits appareils en mélange, 802 kg émis et 1 670 kg évités par tonne (base Empreinte, lu dans un extrait de recherche)"},
    "co2_recyclage_metaux": {"libelle": "CO₂ évité par kg de métal recyclé (kg CO₂e)", "valeur": 1.0, "pas": 0.1, "min": 0, "max": 15,
                             "source": "ordre de grandeur : acier 0,97, cuivre 0,81 (référentiel BIR 2016) ; l'aluminium est bien plus haut ; lu dans un extrait de recherche"},
    "co2_fabrication": {"libelle": "CO₂ de fabrication évité par kg de pièce électronique réemployée (kg CO₂e)", "valeur": 25.0, "pas": 1, "min": 0, "max": 300,
                        "source": "ordre de grandeur cité de seconde main pour l'électronique ; à remplacer par une analyse de cycle de vie"},
}

AMBITION = "Du site à la région"
ETAPES = [("Ateliers du site", "en cours : flux réels mesurés, savoirs à capturer"), ("Production", "prochain lot : unités non conformes, même méthode"),
          ("Autres familles d'équipements", "proposer la démarche"), ("Région", "étendre aux autres sites"),
          ("Autres régions", "quand les gains sont établis : comparer les méthodes")]
DEMANDES = ["Du temps d'experts pour confirmer les catégories et dicter les procédures de test, avant les départs",
            "Les devis des recycleurs pour les familles triées", "Un essai de démontage et de test sur une ou deux familles",
            "Un poste pour le modèle de langage privé : les données ne sortent pas du site"]


# Traduction des textes de ce module. Un texte absent d'ici reste en français : un test vérifie qu'il n'en manque pas.
ANGLAIS = {
    # matières et statuts
    "cuivre": "copper", "aluminium": "aluminium", "terres rares (aimants)": "rare earths (magnets)", "tantale": "tantalum",
    "platinoïdes (palladium)": "platinum-group metals (palladium)", "nickel (inox)": "nickel (stainless steel)",
    "stratégique": "strategic", "critique": "critical",
    "Chine : environ 85 % du raffinage mondial": "China: about 85% of global refining",
    "Chine : environ 56 % de l'aluminium transformé dans le monde": "China: about 56% of the world's processed aluminium",
    "Chine : environ 65 % du raffinage mondial": "China: about 65% of global refining",
    # savoirs manquants et ceux qui les détiennent
    "procédure de test": "test procedure", "coût de réparation": "repair cost", "fiabilité": "reliability",
    "valeur d'une pièce réutilisée": "value of a reused part", "prix recycleur": "recycler price", "poids": "weight",
    "MMICV": "standard cost (MMICV)", "présence dans les FRU rebutées": "presence in scrapped FRUs",
    "réparateurs": "repair technicians", "atelier, finance": "workshop, finance", "ingénieurs terrain, qualité": "field engineers, quality",
    "finance, supply chain": "finance, supply chain", "recycleur, EHS": "recycler, EHS", "atelier (pesée)": "workshop (weighing)", "finance": "finance",
    "réparateurs (audit de démontage)": "repair technicians (teardown audit)", "à préciser": "to be specified",
    # hypothèses du scénario
    "1 USD en euros": "1 USD in euros", "à ajuster au cours du jour": "adjust to the day's rate",
    "Part des pièces électroniques réemployées après test": "Share of electronic parts reused after testing",
    "Part des pièces électroniques réparées puis reposées": "Share of electronic parts repaired and fitted again",
    "inconnue tant qu'aucun essai de réparation n'est fait : à mesurer": "unknown until a repair trial is done: to be measured",
    "Prix d'une pièce réparée, en part de son coût standard (MMICV)": "Price of a repaired part, as a share of its standard cost (MMICV)",
    "hypothèse retenue : le MMICV ; le coût de la réparation elle-même reste à obtenir": "assumption chosen: the MMICV; the cost of the repair itself is still to be obtained",
    "inconnue tant qu'aucun audit de démontage n'est fait : c'est le premier savoir à mesurer": "unknown until a teardown audit is done: the first thing to measure",
    "Valeur d'une pièce réemployée, en part de son coût standard": "Value of a reused part, as a share of its standard cost",
    "à valider avec la finance ; le coût standard n'est pas une valeur de réemploi": "to validate with finance; standard cost is not a reuse value",
    "Part de la masse effectivement triée": "Share of the mass actually sorted", "à mesurer en atelier": "to measure on the shop floor",
    "Prix recycleur des cartes électroniques (€/kg)": "Recycler price for circuit boards (€/kg)",
    "indicatif ; à remplacer par les devis des recycleurs": "indicative; to be replaced by recyclers' quotes",
    "Prix recycleur des câbles (€/kg)": "Recycler price for cables (€/kg)", "indicatif ; à remplacer par les devis": "indicative; to be replaced by quotes",
    "Prix recycleur des autres équipements électriques (€/kg)": "Recycler price for other electrical equipment (€/kg)",
    "Prix recycleur des métaux (€/kg)": "Recycler price for metals (€/kg)",
    "CO₂ évité par kg d'équipement électrique recyclé (kg CO₂e)": "CO₂ avoided per kg of electrical equipment recycled (kg CO₂e)",
    "ordre de grandeur : petits appareils en mélange, 802 kg émis et 1 670 kg évités par tonne (base Empreinte, lu dans un extrait de recherche)":
        "order of magnitude: small mixed appliances, 802 kg emitted and 1,670 kg avoided per tonne (French Base Empreinte, read in a search extract)",
    "CO₂ évité par kg de métal recyclé (kg CO₂e)": "CO₂ avoided per kg of metal recycled (kg CO₂e)",
    "ordre de grandeur : acier 0,97, cuivre 0,81 (référentiel BIR 2016) ; l'aluminium est bien plus haut ; lu dans un extrait de recherche":
        "order of magnitude: steel 0.97, copper 0.81 (BIR 2016 report); aluminium is much higher; read in a search extract",
    "CO₂ de fabrication évité par kg de pièce électronique réemployée (kg CO₂e)": "Manufacturing CO₂ avoided per kg of electronic part reused (kg CO₂e)",
    "ordre de grandeur cité de seconde main pour l'électronique ; à remplacer par une analyse de cycle de vie":
        "second-hand order of magnitude for electronics; to be replaced by a life-cycle assessment",
    # ambition, étapes et demandes par défaut
    "Du site à la région": "From the site to the region",
    "Ateliers du site": "Site workshops", "en cours : flux réels mesurés, savoirs à capturer": "in progress: real flows measured, know-how to capture",
    "Production": "Production", "prochain lot : unités non conformes, même méthode": "next batch: non-conforming units, same method",
    "Autres familles d'équipements": "Other equipment families", "proposer la démarche": "offer the approach",
    "Région": "Region", "étendre aux autres sites": "extend to the other sites",
    "Autres régions": "Other regions", "quand les gains sont établis : comparer les méthodes": "once the gains are established: compare methods",
    "Du temps d'experts pour confirmer les catégories et dicter les procédures de test, avant les départs":
        "Expert time to confirm the categories and dictate the test procedures, before people leave",
    "Les devis des recycleurs pour les familles triées": "Recyclers' quotes for the sorted families",
    "Un essai de démontage et de test sur une ou deux familles": "A teardown-and-test trial on one or two families",
    "Un poste pour le modèle de langage privé : les données ne sortent pas du site": "A workstation for the private language model: the data never leaves the site",
}
_MOIS_EN = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def dire(texte_, langue: str = "fr"):
    """Le texte dans la langue de la page. Seuls les textes de ce module se traduisent ; les autres passent tels quels."""
    return ANGLAIS.get(texte_, texte_) if langue == "en" and isinstance(texte_, str) else texte_


def _periode(texte_: str, langue: str) -> str:
    """Période d'extraction lue dans le classeur. En anglais, les dates « du jj/mm/aaaa au jj/mm/aaaa » sont réécrites
    sans ambiguïté ; une phrase d'une autre forme passe telle quelle."""
    phrase = str(texte_).split(". ")[0]
    if langue != "en":
        return phrase
    m = re.search(r"du (\d{2})/(\d{2})/(\d{4}) au (\d{2})/(\d{2})/(\d{4})(?:, (\d+) jours)?", phrase)
    if not m or not (1 <= int(m.group(2)) <= 12 and 1 <= int(m.group(5)) <= 12):
        return phrase
    date = lambda j, mo, a: f"{int(j)} {_MOIS_EN[int(mo) - 1]} {a}"
    return f"data extracted from {date(*m.group(1, 2, 3))} to {date(*m.group(4, 5, 6))}" + (f", {m.group(7)} days" if m.group(7) else "")


# --------------------------------------------------------------------------- lecture
def _feuilles(chemin: Path) -> list:
    try:
        return pd.ExcelFile(chemin).sheet_names
    except Exception:
        return []


def trouver(dossier) -> tuple:
    """(classeur « composants jetés », classeur « aide à la décision » ou None) : reconnus à leurs feuilles, le plus récent d'abord."""
    jetes = aide = None
    for f in sorted(Path(dossier).glob("*.xlsx"), key=lambda p: p.stat().st_mtime, reverse=True):
        noms = set(_feuilles(f))
        if jetes is None and {"Par composant", "Bacs", "Categories_bacs"} <= noms:
            jetes = f
        if aide is None and "Potentiel_par_voie" in noms:
            aide = f
    if jetes is None:
        raise FileNotFoundError(f"Aucun classeur avec les feuilles « Par composant », « Bacs » et « Categories_bacs » dans {dossier}")
    return jetes, aide


def _nombre(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if np.isfinite(x) else None


def _somme(serie) -> float:
    return float(pd.to_numeric(serie, errors="coerce").fillna(0).sum())


def sans_totaux(t: pd.DataFrame, colonne: str = "Composant") -> pd.DataFrame:
    """Écarte les lignes de total : celles dont la référence vaut « TOTAL » ou manque."""
    if colonne not in t:
        return t
    c = t[colonne].astype(str).str.strip().str.upper()
    return t[t[colonne].notna() & ~c.eq("TOTAL")].copy()


def matieres_de(texte_) -> list:
    """[(matière, statut)] repérées dans un libellé de matériaux ; statut « stratégique », « critique » ou « » (non listée)."""
    t = str(texte_ or "")
    out = []
    for nom, motif, cle in MATIERES:
        if re.search(motif, t, re.I):
            out.append((nom, "stratégique" if cle in risques.STRATEGIQUES_UE else "critique" if cle in risques.CRM_UE else ""))
    return out


def simulation_des_macros(chemin, langue: str = "fr") -> dict | None:
    """Résultats de simulation du dossier (papier/genere/macros.tex), s'ils existent : ils ne décrivent aucun site."""
    f = Path(chemin)
    if not f.is_file():
        return None
    m = dict(re.findall(r"\\newcommand\{\\(\w+)\}\{(.*)\}", f.read_text(encoding="utf-8")))
    def net(cle):
        v = m.get(cle, "").replace("\\,", " ").replace("$", "").strip()
        v = v.replace("\\%", "%") if langue == "en" else v.replace("\\%", " %").replace(".", ",")
        return v or None
    # Un seul résultat est repris : la part de la valeur atteinte, avec la chaîne puis avec la revue seule. Son sens tient
    # d'une graine à l'autre ; les autres compteurs des essais (pièces acceptées, écart de fiabilité, nombres signalés)
    # dépendent trop du montage de l'essai pour être montrés à une direction.
    cles = {"valeur_budget": "SynPolBudgetPart", "valeur_revue_seule": "SynPolRevuePart"}
    out = {k: net(v) for k, v in cles.items()}
    return out if all(out.values()) else None


# --------------------------------------------------------------------------- calcul
def calculer(jetes, aide=None, cortex=None, site: str = "", perimetre: str = "", simulation: dict | None = None, etapes=None, demandes=None,
             ambition: str = "", langue: str = "fr") -> dict:
    """Tout ce que la page affiche. Une valeur inconnue reste None : la page écrit « à obtenir », jamais zéro."""
    if langue not in LANGUES:
        raise ValueError(f"Langue inconnue : {langue!r} (attendu : {', '.join(LANGUES)})")
    pc = sans_totaux(pd.read_excel(jetes, sheet_name="Par composant"))
    bacs = pd.read_excel(jetes, sheet_name="Bacs")
    cb = pd.read_excel(jetes, sheet_name="Categories_bacs")
    u, kg, usd = "Jetés année (u)", "Poids année (kg)", "MMICV année (USD)"
    ateliers = [a for a in pc["Atelier"].astype(str).unique() if a.strip(". ")]
    par_categorie = (pc.groupby(["Catégorie", "Bac"], dropna=False)[[u, kg, usd]].sum().reset_index().sort_values(usd, ascending=False))
    haut = pc.sort_values(usd, ascending=False).head(10)
    electronique = pc[pc["Bac"].astype(str).str.upper().eq("DEEE")]
    mesure = {
        "pieces_an": _somme(pc[u]), "kg_an": _somme(pc[kg]), "usd_an": _somme(pc[usd]), "composants": int(len(pc)),
        "sans_poids": int((pd.to_numeric(pc["Poids unit. (kg)"], errors="coerce").fillna(0) <= 0).sum()),
        "sans_cout": int((pd.to_numeric(pc["MMICV unit. (USD)"], errors="coerce").fillna(0) <= 0).sum()),
        "electronique_usd_an": _somme(electronique[usd]), "electronique_kg_an": _somme(electronique[kg]),
        "par_atelier": [{"atelier": a, "pieces": _somme(g[u]), "kg": _somme(g[kg]), "usd": _somme(g[usd])} for a, g in pc.groupby("Atelier") if str(a).strip(". ")],
        "par_categorie": [{"categorie": str(r["Catégorie"]), "bac": str(r["Bac"]), "pieces": float(r[u]), "kg": float(r[kg]), "usd": float(r[usd])}
                          for _, r in par_categorie.iterrows() if pd.notna(r["Catégorie"])],
        "haut": [{"description": str(r["Description"]), "atelier": str(r["Atelier"]), "categorie": str(r["Catégorie"]), "pieces": _nombre(r[u]),
                  "kg": _nombre(r[kg]), "usd": _nombre(r[usd])} for _, r in haut.iterrows()],
    }
    jours = None
    if {"Estimé composants (kg)", "Estimé (kg/jour)"} <= set(bacs.columns):
        b = bacs[pd.to_numeric(bacs["Estimé (kg/jour)"], errors="coerce") > 0]
        if len(b):
            jours = int(round(float((b["Estimé composants (kg)"] / b["Estimé (kg/jour)"]).median())))
    flux = {"jours": jours, "bacs": [{"bac": str(r["Bac"]), "estime_kg": _nombre(r.get("Estimé composants (kg)")), "pese_kg": _nombre(r.get("Pesé ateliers (kg)")),
                                     "ratio": _nombre(r.get("Pesé / estimé"))} for _, r in bacs.iterrows()
                                    if (_nombre(r.get("Estimé composants (kg)")) or 0) > 0 or (_nombre(r.get("Pesé ateliers (kg)")) or 0) > 0]}
    # familles de la masse du site, pour le scénario de tri
    est_carte = cb["Catégorie"].astype(str).str.upper().str.startswith("CARTE")
    est_cable = cb["Catégorie"].astype(str).str.lower().str.startswith("cable")
    deee, metal = cb["Bac"].astype(str).str.upper().eq("DEEE"), cb["Bac"].astype(str).str.lower().eq("metal")
    familles = {"cartes": _somme(cb.loc[deee & est_carte, "Poids (kg)"]), "cables": _somme(cb.loc[deee & est_cable, "Poids (kg)"]),
                "autres": _somme(cb.loc[deee & ~est_carte & ~est_cable, "Poids (kg)"]), "metaux": _somme(cb.loc[metal, "Poids (kg)"]),
                "non_valorise": _somme(cb.loc[~deee & ~metal, "Poids (kg)"])}
    # matières critiques et stratégiques : masse des composants des catégories qui en contiennent
    total_kg = _somme(cb["Poids (kg)"])
    par_matiere, porteurs = {}, np.zeros(len(cb), dtype=bool)
    for k, (_, r) in enumerate(cb.iterrows()):
        for nom, statut in matieres_de(r.get("Matériaux")):
            if statut:
                porteurs[k] = True
                d = par_matiere.setdefault(nom, {"matiere": dire(nom, langue), "statut": dire(statut, langue), "kg": 0.0, "pieces": 0.0, "categories": 0,
                                                 "dependance": dire(DEPENDANCES.get(nom), langue)})
                d["kg"] += _nombre(r["Poids (kg)"]) or 0.0
                d["pieces"] += _nombre(r["Pièces (u)"]) or 0.0
                d["categories"] += 1
    risque = {"total_kg": total_kg, "porteurs_kg": _somme(cb.loc[porteurs, "Poids (kg)"]), "pieces": _somme(cb["Pièces (u)"]),
              "par_matiere": sorted(par_matiere.values(), key=lambda d: -d["kg"]),
              "precieux_kg": _somme(cb.loc[cb["Matériaux"].astype(str).str.contains(PRECIEUX, regex=True), "Poids (kg)"]),
              "sans_matiere_kg": _somme(cb.loc[cb["Matériaux"].isna() | cb["Matériaux"].astype(str).str.strip().isin(["", "n.d."]), "Poids (kg)"])}
    hypotheses = {k: {**h, "libelle": dire(h["libelle"], langue), "source": dire(h["source"], langue)} for k, h in HYPOTHESES.items()}
    return {"langue": langue, "site": site, "perimetre": perimetre or (" and " if langue == "en" else " et ").join(ateliers),
            "genere_le": datetime.now().isoformat(timespec="minutes"),
            "mesure": mesure, "flux": flux, "collectes": _collectes(jetes), "familles": familles, "risque": risque, "savoir": _savoir(aide, langue), "fiabilite": _fiabilite(aide),
            "memoire": _memoire(cortex), "simulation": simulation, "hypotheses": hypotheses, "ambition": ambition or dire(AMBITION, langue),
            "etapes": [list(e) for e in etapes] if etapes else [[dire(a, langue), dire(b, langue)] for a, b in ETAPES],
            "demandes": list(demandes) if demandes else [dire(x, langue) for x in DEMANDES]}


def _collectes(jetes) -> dict | None:
    """Masse pesée à chaque collecte, par mois et par bac : la seule série datée du classeur. None si la feuille manque.
    Un mois sans collecte vaut zéro kilogramme pesé : c'est une mesure, pas une valeur inconnue."""
    if "Collectes" not in _feuilles(jetes):
        return None
    c = sans_totaux(pd.read_excel(jetes, sheet_name="Collectes"), "Catégorie")
    if not {"Catégorie", "Date", "Déchet (kg)"} <= set(c.columns):
        return None
    c["Date"] = pd.to_datetime(c["Date"], errors="coerce")
    c["kg"] = pd.to_numeric(c["Déchet (kg)"], errors="coerce")
    c = c.dropna(subset=["Date", "kg"])
    if c.empty:
        return None
    c["mois"] = c["Date"].dt.to_period("M")
    mois = pd.period_range(c["mois"].min(), c["mois"].max(), freq="M")
    t = c.pivot_table(index="mois", columns="Catégorie", values="kg", aggfunc="sum").reindex(mois).fillna(0.0)
    total = float(t.to_numpy().sum())
    grandes = [k for k in t.sum().sort_values(ascending=False).index if t[k].sum() >= 0.01 * total]
    series = [{"bac": str(k), "kg": [float(x) for x in t[k]]} for k in grandes]
    petites = [k for k in t.columns if k not in grandes]
    if petites:
        series.append({"bac": "autres", "kg": [float(x) for x in t[petites].sum(axis=1)]})
    par_mois = t.sum(axis=1)
    out = {"mois": [str(m) for m in mois], "series": series, "collectes": int(len(c)), "derniere": c["Date"].max().date().isoformat(),
           "douze_mois_kg": None, "douze_mois_avant_kg": None, "mois_vides_avant": None}
    if len(mois) >= 12:
        out["douze_mois_kg"] = float(par_mois.iloc[-12:].sum())
    if len(mois) >= 24:                                         # un mois sans aucune collecte peut être un mois non saisi : on le dit
        avant = par_mois.iloc[-24:-12]
        out["douze_mois_avant_kg"], out["mois_vides_avant"] = float(avant.sum()), int((avant <= 0).sum())
    return out


ETATS_DE_POSE = (("neuve", "neuve"), ("réparée", "reparee"), ("récupérée", "recuperee"))   # début de « Pièce posée » -> clé de la page
SEUIL_PANNES = 20                        # en dessous, une part de pannes au jour 0 ne dit rien : le point n'est pas tracé


def _fiabilite(aide) -> dict | None:
    """Pannes terrain selon l'état de la pièce à la pose (neuve, réparée, récupérée) : part des pannes survenue au jour 0.
    C'est une part des pannes enregistrées, pas une probabilité de panne : le parc installé n'est pas dans le classeur.
    None sans le classeur, sans la feuille ou sans ses colonnes."""
    if aide is None or "Fiabilite" not in _feuilles(aide):
        return None
    fi = pd.read_excel(aide, sheet_name="Fiabilite")
    if not {"Base posée", "Pièce posée", "Lignes", "elf_days = 0 (part)"} <= set(fi.columns):
        return None
    fi = fi.assign(n=pd.to_numeric(fi["Lignes"], errors="coerce"), j0=pd.to_numeric(fi["elf_days = 0 (part)"], errors="coerce")).dropna(subset=["n", "j0"])
    fi = fi[fi["n"] > 0]
    if fi.empty:
        return None
    fi["etat"] = [next((cle for debut, cle in ETATS_DE_POSE if str(x).strip().lower().startswith(debut)), None) for x in fi["Pièce posée"]]

    def part(g):                                                 # la part d'un groupe est la moyenne des parts pondérée par les pannes
        return {"pannes": int(g["n"].sum()), "jour0": float((g["n"] * g["j0"]).sum() / g["n"].sum())}

    def vrai(colonne):
        return fi[colonne].astype(str).str.strip().str.lower().isin(["true", "1", "oui", "vrai"]) if colonne in fi else pd.Series(False, index=fi.index)

    ici, pieces = vrai("Dans nos FRU"), []
    for base, g in fi[fi["etat"].notna()].groupby("Base posée"):
        etats = {cle: part(g[g["etat"] == cle]) for _, cle in ETATS_DE_POSE if g.loc[g["etat"] == cle, "n"].sum() >= SEUIL_PANNES}
        if len(etats) >= 2:                                      # une pièce n'est montrée que si deux états se comparent
            nom = str(g["Description"].iloc[0]).strip() if "Description" in g and pd.notna(g["Description"].iloc[0]) else ""
            pieces.append({"description": nom or str(base), "pannes": int(g["n"].sum()), "ici": bool(ici[g.index].any()), "etats": etats})
    pieces.sort(key=lambda p: (not p["ici"], -p["pannes"]))
    return {"pannes": int(fi["n"].sum()), "pannes_ici": int(fi.loc[ici, "n"].sum()), "versions": int(len(fi)),
            "dans_composants": int(vrai("Dans nos composants").sum()) if "Dans nos composants" in fi else None, "seuil": SEUIL_PANNES,
            "par_etat": [{"etat": cle, **part(fi[fi["etat"] == cle])} for _, cle in ETATS_DE_POSE if (fi["etat"] == cle).any()], "pieces": pieces[:8]}


def _savoir(aide, langue: str = "fr") -> dict | None:
    """Ce qui manque encore par composant, et qui le sait. None sans le classeur d'aide à la décision."""
    if aide is None:
        return None
    pv = pd.read_excel(aide, sheet_name="Potentiel_par_voie")
    compte = {}
    for t in pv.get("Données manquantes", pd.Series(dtype=object)).dropna():
        for x in str(t).split(","):
            if x.strip():
                compte[x.strip()] = compte.get(x.strip(), 0) + 1
    out = {"composants": int(len(pv)), "champs": len(DETENTEURS),
           "manques": sorted(({"quoi": dire(k, langue), "n": n, "qui": dire(DETENTEURS.get(k, "à préciser"), langue)} for k, n in compte.items()), key=lambda d: -d["n"]),
           "nature_connue": int(pv["Nature réelle"].notna().sum()) if "Nature réelle" in pv else None,
           "fabricant_connu": int(pv["Fabricant"].notna().sum()) if "Fabricant" in pv else None, "evenements_terrain": None, "periode_terrain": None, "periode": None}
    out["a_capturer"] = int(sum(d["n"] for d in out["manques"]))
    out["connus"] = int(len(pv) * len(DETENTEURS) - out["a_capturer"])
    feuilles = set(_feuilles(aide))
    if "Fiabilite" in feuilles:
        fi = pd.read_excel(aide, sheet_name="Fiabilite")
        if "Lignes" in fi:
            out["evenements_terrain"] = int(_somme(fi["Lignes"]))
            dates = pd.to_datetime(pd.concat([fi.get("Première date", pd.Series(dtype=object)), fi.get("Dernière date", pd.Series(dtype=object))]), errors="coerce").dropna()
            if len(dates):
                lien = "to" if langue == "en" else "à"
                out["periode_terrain"] = f"{dates.min().year} {lien} {dates.max().year}" if dates.min().year != dates.max().year else str(dates.min().year)
    if "Lisez_moi" in feuilles:
        lm = pd.read_excel(aide, sheet_name="Lisez_moi")
        q = lm[lm.iloc[:, 0].astype(str).str.strip().eq("Quantités")]
        if len(q):
            out["periode"] = _periode(q.iloc[0, 1], langue)
    return out


def _memoire(cortex) -> dict | None:
    """Ce que la base de connaissance a déjà retenu sur le site. None tant qu'elle n'existe pas : rien n'est inventé."""
    if cortex is None or not Path(cortex).is_file():
        return None
    from . import composition as C
    from . import cortex as K
    with K.Cortex(cortex) as cx:
        b = cx.bilan(C.DOMAINE, C.ATTRIBUT)
        f = cx.fiabilites(C.DOMAINE, C.ATTRIBUT)
    return {"sujets": int(b["sujets"]), "affirmations": int(b["affirmations"]), "validations": int(b["sujets validés"]),
            "sources": [{"source": str(r["Type de source"]), "depart": _nombre(r["A priori (hypothèse)"]), "verifiees": int(r["Affirmations vérifiées"]),
                         "fiabilite": _nombre(r["Fiabilité"])} for _, r in f.iterrows() if int(r["Affirmations vérifiées"]) > 0]}


# --------------------------------------------------------------------------- page
def construire(donnees: dict, chemin) -> Path:
    gabarit = GABARIT.read_text(encoding="utf-8")
    if gabarit.count(MARQUE) != 1:
        raise ValueError(f"Gabarit du tableau DMS invalide : repère {MARQUE} attendu une fois")
    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    if donnees.get("langue") == "en":
        gabarit = gabarit.replace('<html lang="fr">', '<html lang="en">', 1)
    with open(chemin, "w", encoding="utf-8", newline="\n") as f:
        f.write(gabarit.replace(MARQUE, json_integre(donnees)))
    return chemin


def lire_reglages(chemin) -> dict:
    """Réglages du poste (JSON). Seules les clés connues sont gardées ; un fichier absent ou mal formé est une erreur dite."""
    if not chemin:
        return {}
    try:
        r = json.loads(Path(chemin).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise SystemExit(f"Réglages illisibles ({chemin}) : {e}")
    if not isinstance(r, dict):
        raise SystemExit(f"Réglages invalides ({chemin}) : un objet JSON est attendu")
    return {k: r[k] for k in ("site", "perimetre", "langue", "ambition", "etapes", "demandes") if r.get(k)}


def main(argv=None) -> int:
    import argparse
    a = argparse.ArgumentParser(prog="python -m erc.dms", description="Écrit le tableau DMS (une page autonome) depuis les classeurs d'analyse du site")
    a.add_argument("--classeurs", required=True, help="dossier qui contient les classeurs « composants jetés » et « aide à la décision »")
    a.add_argument("--reglages", help="fichier JSON du poste : site, perimetre, langue, ambition, etapes [[titre, texte], ...], demandes [...]")
    a.add_argument("--langue", choices=LANGUES, help="langue de la page (défaut : celle des réglages, sinon fr)")
    a.add_argument("--site", default="", help="nom du site, affiché en tête (jamais écrit dans le dossier)")
    a.add_argument("--perimetre", default="", help="périmètre affiché ; par défaut les ateliers du classeur")
    a.add_argument("--cortex", help="base de connaissance du dossier (cortex), pour afficher ce qu'elle a retenu")
    a.add_argument("--sortie", help=f"fichier à écrire (défaut : {NOM_PAGE} dans le dossier des classeurs)")
    o = a.parse_args(argv)
    jetes, aide = trouver(o.classeurs)
    r = lire_reglages(o.reglages)
    langue = o.langue or r.get("langue", "fr")
    if langue not in LANGUES:
        raise SystemExit(f"Langue inconnue dans les réglages : {langue!r} (attendu : {', '.join(LANGUES)})")
    simulation = simulation_des_macros(Path(__file__).resolve().parent.parent / "papier" / "genere" / "macros.tex", langue)
    d = calculer(jetes, aide, o.cortex, o.site or r.get("site", ""), o.perimetre or r.get("perimetre", ""), simulation, r.get("etapes"), r.get("demandes"),
                 r.get("ambition", ""), langue)
    page = construire(d, o.sortie or Path(o.classeurs) / NOM_PAGE)
    m = d["mesure"]
    print(f"Tableau DMS : {page}")
    milliers = lambda x: f"{x:,.0f}".replace(",", " ")
    print(f"Mesuré : {milliers(m['pieces_an'])} pièces, {milliers(m['kg_an'])} kg et {milliers(m['usd_an'])} USD au coût standard par an ({d['perimetre']}).")
    print("Classeurs lus : " + jetes.name + (" ; " + aide.name if aide else " ; pas de classeur d'aide à la décision : les savoirs à capturer ne sont pas affichés"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
