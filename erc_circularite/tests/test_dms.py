"""Tableau DMS : il lit les classeurs d'analyse, écarte les lignes de total, laisse inconnu ce qui l'est, et écrit une
page autonome. Les classeurs de ces tests sont fictifs."""
import json
import re
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from erc import composition as C  # noqa: E402
from erc import cortex as K  # noqa: E402
from erc import dms  # noqa: E402

U, KG, USD = "Jetés année (u)", "Poids année (kg)", "MMICV année (USD)"


def classeur_jetes(dossier: Path, collectes: bool = True) -> Path:
    """Classeur « composants jetés » fictif : deux ateliers, une ligne TOTAL par feuille, une pièce sans poids ni coût."""
    pc = pd.DataFrame([
        {"Atelier": "A", "Composant": "C-1", "Description": "Carte de commande", "Catégorie": "CARTE X", "Bac": "DEEE", U: 100, "Poids unit. (kg)": 0.5, KG: 50.0, "MMICV unit. (USD)": 20.0, USD: 2000.0},
        {"Atelier": "A", "Composant": "C-2", "Description": "Capot", "Catégorie": "Cover", "Bac": "Metal", U: 10, "Poids unit. (kg)": 2.0, KG: 20.0, "MMICV unit. (USD)": 5.0, USD: 50.0},
        {"Atelier": "B", "Composant": "C-3", "Description": "Câble", "Catégorie": "Cables (Std)", "Bac": "DEEE", U: 40, "Poids unit. (kg)": 0.25, KG: 10.0, "MMICV unit. (USD)": 2.5, USD: 100.0},
        {"Atelier": "B", "Composant": "C-4", "Description": "Joint", "Catégorie": "Other", "Bac": "DIB", U: 7, "Poids unit. (kg)": None, KG: None, "MMICV unit. (USD)": None, USD: None},
        {"Atelier": None, "Composant": "TOTAL", "Description": None, "Catégorie": None, "Bac": None, U: 157, "Poids unit. (kg)": None, KG: 80.0, "MMICV unit. (USD)": None, USD: 2150.0},
    ])
    bacs = pd.DataFrame([
        {"Bac": "DEEE", "Estimé composants (kg)": 60.0, "Estimé (kg/jour)": 0.6, "Pesé ateliers (kg)": 54.0, "Pesé / estimé": 0.9},
        {"Bac": "Metal", "Estimé composants (kg)": 20.0, "Estimé (kg/jour)": 0.2, "Pesé ateliers (kg)": None, "Pesé / estimé": None},
        {"Bac": "Verre", "Estimé composants (kg)": 0.0, "Estimé (kg/jour)": 0.0, "Pesé ateliers (kg)": 0.0, "Pesé / estimé": None},
    ])
    cb = pd.DataFrame([
        {"Bac": "DEEE", "Catégorie": "CARTE X", "Pièces (u)": 100, "Poids (kg)": 50.0, "Matériaux": "FR4+Cu+un peu Au+soudure"},
        {"Bac": "DEEE", "Catégorie": "Cables (Std)", "Pièces (u)": 40, "Poids (kg)": 10.0, "Matériaux": "Cu+PVC"},
        {"Bac": "DEEE", "Catégorie": "Moteur", "Pièces (u)": 2, "Poids (kg)": 4.0, "Matériaux": "Al/acier+PCB+aimant NdFeB"},
        {"Bac": "Metal", "Catégorie": "Cover", "Pièces (u)": 10, "Poids (kg)": 20.0, "Matériaux": "acier"},
        {"Bac": "DIB", "Catégorie": "Other", "Pièces (u)": 7, "Poids (kg)": 1.0, "Matériaux": None},
    ])
    f = dossier / "jetes.xlsx"
    with pd.ExcelWriter(f) as x:
        pc.to_excel(x, sheet_name="Par composant", index=False)
        bacs.to_excel(x, sheet_name="Bacs", index=False)
        cb.to_excel(x, sheet_name="Categories_bacs", index=False)
        if collectes:
            mois = pd.period_range("2024-01", "2025-12", freq="M")
            lignes = [{"Catégorie": "DEEE", "Date": m.to_timestamp() + pd.Timedelta(days=9), "Contenants": 1, "Déchet (kg)": 100.0, "Intervalle (j)": 30}
                      for m in mois if str(m) != "2024-03"]                                   # un mois sans collecte la première année
            lignes.append({"Catégorie": "Carton", "Date": pd.Timestamp("2025-06-02"), "Contenants": 1, "Déchet (kg)": 5.0, "Intervalle (j)": None})
            lignes.append({"Catégorie": "TOTAL", "Date": None, "Contenants": None, "Déchet (kg)": 2305.0, "Intervalle (j)": None})
            pd.DataFrame(lignes).to_excel(x, sheet_name="Collectes", index=False)
    return f


def classeur_aide(dossier: Path) -> Path:
    pv = pd.DataFrame({"Référence": ["C-1", "C-2", "C-3"], "Nature réelle": ["commande de puissance", None, None], "Fabricant": [None, None, "Fictif SA"],
                       "Données manquantes": ["prix recycleur, fiabilité", "prix recycleur, poids", None]})
    fi = pd.DataFrame({"Base posée": ["B-1", "B-1", "B-2", "B-2"], "Pièce posée": ["Neuve", "Réparée (-R)", "Neuve", "Récupérée (-H)"], "Lignes": [30, 12, 40, 20],
                       "elf_days = 0 (part)": [0.10, 0.50, 0.05, 0.25], "Description": ["Alimentation fictive", "Alimentation fictive", "Carte fictive", "Carte fictive"],
                       "Dans nos FRU": [False, False, True, True], "Dans nos composants": [False, False, False, False],
                       "Première date": ["2022-01-05", "2022-06-01", "2022-03-01", "2022-04-01"], "Dernière date": ["2023-11-30", "2023-02-01", "2023-01-01", "2023-05-01"]})
    lm = pd.DataFrame({"Élément": ["Quantités", "Poids"], "Contenu": ["Extractions du 01/01/2030 au 22/01/2030. Aucune projection.", "pesée"]})
    f = dossier / "aide.xlsx"
    with pd.ExcelWriter(f) as x:
        pv.to_excel(x, sheet_name="Potentiel_par_voie", index=False)
        fi.to_excel(x, sheet_name="Fiabilite", index=False)
        lm.to_excel(x, sheet_name="Lisez_moi", index=False)
    return f


def test_les_lignes_de_total_ne_sont_pas_comptees(tmp_path):
    d = dms.calculer(classeur_jetes(tmp_path))
    m = d["mesure"]
    assert (m["pieces_an"], m["kg_an"], m["usd_an"]) == (157.0, 80.0, 2150.0)          # et non le double
    assert m["composants"] == 4 and m["sans_poids"] == 1 and m["sans_cout"] == 1
    assert {a["atelier"]: a["pieces"] for a in m["par_atelier"]} == {"A": 110.0, "B": 47.0}
    assert d["perimetre"] == "A et B" and d["site"] == ""
    assert m["electronique_usd_an"] == 2100.0 and m["electronique_kg_an"] == 60.0
    assert m["haut"][0]["description"] == "Carte de commande" and m["par_categorie"][0]["categorie"] == "CARTE X"
    t = pd.DataFrame({"Composant": ["a", "total ", None], "x": [1, 2, 3]})
    assert list(dms.sans_totaux(t)["x"]) == [1]


def test_ce_qui_est_inconnu_reste_inconnu(tmp_path):
    d = dms.calculer(classeur_jetes(tmp_path, collectes=False))
    assert d["savoir"] is None and d["memoire"] is None and d["simulation"] is None and d["collectes"] is None
    bacs = {b["bac"]: b for b in d["flux"]["bacs"]}
    assert set(bacs) == {"DEEE", "Metal"}                                                # un bac sans rien n'est pas affiché
    assert bacs["Metal"]["pese_kg"] is None and bacs["Metal"]["ratio"] is None           # pas pesé : inconnu, pas zéro
    assert bacs["DEEE"]["ratio"] == 0.9 and d["flux"]["jours"] == 100
    assert d["risque"]["sans_matiere_kg"] == 1.0
    json.dumps(d, allow_nan=False)                                                       # rien qui ne s'écrive pas en JSON


def test_matieres_et_familles(tmp_path):
    d = dms.calculer(classeur_jetes(tmp_path))
    assert d["familles"] == {"cartes": 50.0, "cables": 10.0, "autres": 4.0, "metaux": 20.0, "non_valorise": 1.0}
    r = d["risque"]
    assert r["total_kg"] == 85.0 and r["porteurs_kg"] == 64.0 and r["precieux_kg"] == 50.0
    par = {x["matiere"]: x for x in r["par_matiere"]}
    assert par["cuivre"]["kg"] == 60.0 and par["cuivre"]["categories"] == 2 and par["cuivre"]["statut"] == "stratégique"
    assert par["aluminium"]["kg"] == 4.0 and par["terres rares (aimants)"]["pieces"] == 2.0
    assert par["cuivre"]["dependance"] is None and "Chine" in par["terres rares (aimants)"]["dependance"]
    assert dms.matieres_de("acier") == [] and dms.matieres_de(None) == []
    assert [n for n, _ in dms.matieres_de("condensateur Ta + inox")] == ["tantale", "nickel (inox)"]
    assert set(dms.DEPENDANCES) <= {n for n, _, _ in dms.MATIERES}


def test_collectes_par_mois(tmp_path):
    k = dms.calculer(classeur_jetes(tmp_path))["collectes"]
    assert k["mois"][0] == "2024-01" and k["mois"][-1] == "2025-12" and len(k["mois"]) == 24
    assert k["collectes"] == 24 and k["derniere"] == "2025-12-10"                        # la ligne TOTAL n'est pas une collecte
    assert [s["bac"] for s in k["series"]] == ["DEEE", "autres"]                         # le carton, sous 1 %, est regroupé
    assert k["series"][0]["kg"][2] == 0.0 and sum(k["series"][1]["kg"]) == 5.0
    assert k["douze_mois_kg"] == 1205.0 and k["douze_mois_avant_kg"] == 1100.0 and k["mois_vides_avant"] == 1


def test_savoirs_a_capturer(tmp_path):
    s = dms.calculer(classeur_jetes(tmp_path), classeur_aide(tmp_path))["savoir"]
    assert s["composants"] == 3 and s["a_capturer"] == 4 and s["connus"] == 3 * len(dms.DETENTEURS) - 4
    assert s["manques"][0] == {"quoi": "prix recycleur", "n": 2, "qui": "recycleur, EHS"}
    assert s["nature_connue"] == 1 and s["fabricant_connu"] == 1
    assert s["evenements_terrain"] == 102 and s["periode_terrain"] == "2022 à 2023"
    assert s["periode"] == "Extractions du 01/01/2030 au 22/01/2030"


def test_memoire_lue_dans_la_base_de_connaissance(tmp_path):
    assert dms._memoire(None) is None and dms._memoire(tmp_path / "absente.sqlite") is None
    base = tmp_path / "cortex.sqlite"
    with K.Cortex(base) as cx:
        for sujet, dite in (("P1", "cuivre"), ("P2", "acier"), ("P3", "cuivre")):
            cx.affirmer(C.DOMAINE, sujet, C.ATTRIBUT, dite, "règle", "règle 1")
        cx.valider(C.DOMAINE, "P1", C.ATTRIBUT, "cuivre", "expert")
        cx.valider(C.DOMAINE, "P2", C.ATTRIBUT, "aluminium", "expert")
    m = dms._memoire(base)
    assert m["affirmations"] == 3 and m["validations"] == 2
    regle = {x["source"]: x for x in m["sources"]}["règle"]
    assert regle["verifiees"] == 2 and 0 < regle["fiabilite"] < regle["depart"]          # une erreur sur deux : la fiabilité baisse



def test_risque_de_panne_lu_dans_les_pannes_terrain(tmp_path):
    """Part des pannes au jour 0 selon l'état de la pièce à la pose : une moyenne pondérée par les pannes, jamais une
    probabilité. Une pièce n'est montrée que si deux états comptent chacun assez de pannes."""
    aide = classeur_aide(tmp_path)
    f = dms._fiabilite(aide)
    assert (f["pannes"], f["pannes_ici"], f["versions"], f["dans_composants"], f["seuil"]) == (102, 60, 4, 0, dms.SEUIL_PANNES)
    etats = {e["etat"]: e for e in f["par_etat"]}
    assert list(etats) == ["neuve", "reparee", "recuperee"] and etats["neuve"]["pannes"] == 70
    assert etats["neuve"]["jour0"] == pytest.approx((30 * 0.10 + 40 * 0.05) / 70) and etats["reparee"]["jour0"] == pytest.approx(0.50)
    assert [p["description"] for p in f["pieces"]] == ["Carte fictive"]                 # B-1 : la pièce réparée a moins de pannes que le seuil
    assert f["pieces"][0]["ici"] and set(f["pieces"][0]["etats"]) == {"neuve", "recuperee"}
    assert dms._fiabilite(None) is None and dms.calculer(classeur_jetes(tmp_path))["fiabilite"] is None
    sans = tmp_path / "sans.xlsx"                                                        # feuille présente, colonnes absentes : rien, pas zéro
    with pd.ExcelWriter(sans) as x:
        pd.DataFrame({"Lignes": [3]}).to_excel(x, sheet_name="Fiabilite", index=False)
    assert dms._fiabilite(sans) is None
    d = dms.calculer(classeur_jetes(tmp_path), aide, langue="en")
    page = dms.construire(d, tmp_path / "p.html").read_text(encoding="utf-8")
    assert d["fiabilite"]["pieces"] and "Carte fictive" in page and 'id="voies"' in page and 'id="fiabilite"' in page and 'id="lecture"' in page


def test_simulation_lue_dans_les_macros(tmp_path):
    assert dms.simulation_des_macros(tmp_path / "absent.tex") is None
    f = tmp_path / "macros.tex"
    cles = ["SynPolBudgetPart", "SynPolRevuePart"]
    f.write_text("\n".join(f"\\newcommand{{\\{c}}}{{0.5\\%}}" for c in cles[:-1]), encoding="utf-8")
    assert dms.simulation_des_macros(f) is None                                          # une valeur manque : rien n'est affiché
    f.write_text("\n".join(f"\\newcommand{{\\{c}}}{{0.5\\%}}" for c in cles), encoding="utf-8")
    assert dms.simulation_des_macros(f)["valeur_budget"] == "0,5 %" and dms.simulation_des_macros(f, "en")["valeur_budget"] == "0.5%"
    reelles = dms.simulation_des_macros(Path(dms.__file__).resolve().parent.parent / "papier" / "genere" / "macros.tex")
    # Seule la comparaison de valeur est montrée : les autres compteurs des essais ne quittent pas le papier.
    assert reelles and set(reelles) == {"valeur_budget", "valeur_revue_seule"} and all(v.endswith("%") for v in reelles.values())


def test_page_autonome(tmp_path):
    site = "Site d'essai </script><b>"                       # un nom hostile ne referme pas la balise des données
    d = dms.calculer(classeur_jetes(tmp_path), classeur_aide(tmp_path), site=site, etapes=[("Un", "premier pas")], demandes=["Une demande"], ambition="Un but")
    page = dms.construire(d, tmp_path / "sortie" / "page.html").read_text(encoding="utf-8")
    assert dms.MARQUE not in page and "Carte de commande" in page and "Un but" in page and '<html lang="fr">' in page
    donnees = json.loads(page.split('<script id="donnees" type="application/json">', 1)[1].split("</script>", 1)[0])
    assert donnees["site"] == site and donnees["etapes"] == [["Un", "premier pas"]] and donnees["demandes"] == ["Une demande"] and donnees["langue"] == "fr"
    # rien ne se charge d'ailleurs : ni script, ni feuille de style, ni image, ni police
    assert not re.search(r"""(?:src|href)\s*=\s*["'](?:https?:)?//""", page) and "@import" not in page and "url(" not in page
    assert set(re.findall(r"https?://[^\s\"'<>)]+", page)) <= {"http://www.w3.org/2000/svg"}
    assert "innerHTML" not in page and "document.write" not in page                       # le texte des classeurs n'est jamais lu comme du HTML
    for nature in ("mesuré", "estimé", "à obtenir", "simulation", "measured", "estimated", "not yet known"):
        assert nature in page
    gabarit = dms.GABARIT.read_text(encoding="utf-8")
    assert gabarit.count(dms.MARQUE) == 1 and 'lang="fr"' in gabarit and "prefers-color-scheme: dark" in gabarit
    assert set(re.findall(r"\bH\.(\w+)", gabarit)) == set(dms.HYPOTHESES)                 # le scénario n'emploie que des hypothèses déclarées


def test_reglages_du_poste(tmp_path):
    assert dms.lire_reglages(None) == {}
    f = tmp_path / "reglages.json"
    f.write_text(json.dumps({"site": "Site d'essai", "etapes": [["Un", "deux"]], "inconnue": 1, "demandes": []}), encoding="utf-8")
    assert dms.lire_reglages(f) == {"site": "Site d'essai", "etapes": [["Un", "deux"]]}
    f.write_text(json.dumps({"langue": "en"}), encoding="utf-8")
    assert dms.lire_reglages(f) == {"langue": "en"}
    f.write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(SystemExit):
        dms.lire_reglages(f)
    with pytest.raises(SystemExit):
        dms.lire_reglages(tmp_path / "absent.json")


def test_commande(tmp_path, capsys):
    classeur_jetes(tmp_path)
    classeur_aide(tmp_path)
    (tmp_path / "reglages.json").write_text(json.dumps({"site": "Site d'essai", "ambition": "Un but"}), encoding="utf-8")
    assert dms.main(["--classeurs", str(tmp_path), "--reglages", str(tmp_path / "reglages.json")]) == 0
    sortie = capsys.readouterr().out
    assert "157 pièces, 80 kg et 2 150 USD" in sortie and "jetes.xlsx ; aide.xlsx" in sortie
    page = (tmp_path / dms.NOM_PAGE).read_text(encoding="utf-8")
    assert "Site d'essai" in page and "Un but" in page
    (tmp_path / "reglages.json").write_text(json.dumps({"langue": "en"}), encoding="utf-8")
    assert dms.main(["--classeurs", str(tmp_path), "--reglages", str(tmp_path / "reglages.json"), "--sortie", str(tmp_path / "en.html")]) == 0
    assert '"langue":"en"' in (tmp_path / "en.html").read_text(encoding="utf-8")
    assert dms.main(["--classeurs", str(tmp_path), "--reglages", str(tmp_path / "reglages.json"), "--langue", "fr", "--sortie", str(tmp_path / "fr.html")]) == 0
    assert '"langue":"fr"' in (tmp_path / "fr.html").read_text(encoding="utf-8")                    # la commande prime sur les réglages
    (tmp_path / "reglages.json").write_text(json.dumps({"langue": "de"}), encoding="utf-8")
    with pytest.raises(SystemExit):
        dms.main(["--classeurs", str(tmp_path), "--reglages", str(tmp_path / "reglages.json")])
    vide = tmp_path / "vide"
    vide.mkdir()
    with pytest.raises(FileNotFoundError):
        dms.trouver(vide)


def test_le_module_ne_nomme_aucun_site():
    """Les valeurs de départ sont génériques : le nom du site et sa feuille de route viennent du fichier de réglages."""
    assert dms.AMBITION == "Du site à la région" and dms.ETAPES[0][0] == "Ateliers du site"
    for h in dms.HYPOTHESES.values():
        assert {"libelle", "valeur", "pas", "min", "max", "source"} <= set(h) and h["min"] <= h["valeur"] <= h["max"] and h["source"].strip()


def _textes_du_gabarit() -> dict:
    gabarit = dms.GABARIT.read_text(encoding="utf-8")
    return json.loads(gabarit.split('<script id="textes" type="application/json">', 1)[1].split("</script>", 1)[0])


def _forme(v):
    """Forme d'un texte du gabarit : ses repères {0}, {1}... (ou, pour une liste ou un dictionnaire, la forme de ses éléments)."""
    if isinstance(v, dict):
        return {k: _forme(x) for k, x in v.items() if k != "bacs"}
    if isinstance(v, list):
        return [_forme(x) for x in v]
    return sorted(set(re.findall(r"\{\w\}", v)))


def test_les_deux_langues_du_gabarit_disent_la_meme_chose():
    textes = _textes_du_gabarit()
    assert set(textes) == set(dms.LANGUES)
    assert _forme(textes["fr"]) == _forme(textes["en"])                                  # mêmes clés, mêmes repères
    gabarit = dms.GABARIT.read_text(encoding="utf-8")
    script = gabarit.split("</script>")[-2]
    employees = set(re.findall(r'\bt\("(\w+)"', script)) | set(re.findall(r"\bT\.(\w+)", script))
    assert employees and not employees - set(textes["fr"]), sorted(employees - set(textes["fr"]))
    assert not set(textes["fr"]) - employees, sorted(set(textes["fr"]) - employees)       # aucun texte mort
    for cle, v in textes["en"].items():                                                   # l'anglais n'est pas resté en français
        if isinstance(v, str) and cle not in ("simu_contre", "tuile_jete_detail"):
            assert v != textes["fr"][cle], cle


def test_tout_texte_du_module_a_son_anglais():
    attendus = {n for n, _, _ in dms.MATIERES} | {"stratégique", "critique", "à préciser", dms.AMBITION} | set(dms.DEPENDANCES.values())
    attendus |= set(dms.DETENTEURS) | set(dms.DETENTEURS.values()) | set(dms.DEMANDES) | {x for e in dms.ETAPES for x in e}
    attendus |= {h[c] for h in dms.HYPOTHESES.values() for c in ("libelle", "source")}
    assert not attendus - set(dms.ANGLAIS), sorted(attendus - set(dms.ANGLAIS))
    assert not set(dms.ANGLAIS) - attendus, sorted(set(dms.ANGLAIS) - attendus)           # aucune traduction orpheline
    assert dms.dire("cuivre", "en") == "copper" and dms.dire("cuivre") == "cuivre" and dms.dire(None, "en") is None
    assert dms.dire("Carte de commande", "en") == "Carte de commande"                    # un libellé du classeur n'est pas traduit


def test_page_en_anglais(tmp_path):
    d = dms.calculer(classeur_jetes(tmp_path), classeur_aide(tmp_path), langue="en")
    assert d["langue"] == "en" and d["perimetre"] == "A and B" and d["ambition"] == "From the site to the region"
    assert d["etapes"][0] == ["Site workshops", "in progress: real flows measured, know-how to capture"] and len(d["demandes"]) == len(dms.DEMANDES)
    assert {x["matiere"] for x in d["risque"]["par_matiere"]} == {"copper", "aluminium", "rare earths (magnets)"}
    assert {x["statut"] for x in d["risque"]["par_matiere"]} == {"strategic"}
    s = d["savoir"]
    assert s["manques"][0] == {"quoi": "recycler price", "n": 2, "qui": "recycler, EHS"} and s["periode_terrain"] == "2022 to 2023"
    assert s["periode"] == "data extracted from 1 Jan 2030 to 22 Jan 2030"
    assert d["hypotheses"]["change"]["libelle"] == "1 USD in euros" and d["hypotheses"]["change"]["valeur"] == dms.HYPOTHESES["change"]["valeur"]
    assert dms.HYPOTHESES["change"]["libelle"] == "1 USD en euros"                       # les valeurs de départ ne sont pas modifiées
    francais = dms.calculer(classeur_jetes(tmp_path), classeur_aide(tmp_path))
    for cle in ("mesure", "flux", "collectes", "familles"):                              # la langue ne change aucun chiffre
        assert d[cle] == francais[cle]
    page = dms.construire(d, tmp_path / "en.html").read_text(encoding="utf-8")
    assert '<html lang="en">' in page and '"langue":"en"' in page
    assert dms._periode("Extractions, du 12/10/2026 au 02/11/2026, 22 jours extraits. Suite.", "en") == "data extracted from 12 Oct 2026 to 2 Nov 2026, 22 days"
    assert dms._periode("Extractions, du 12/10/2026 au 02/11/2026, 22 jours extraits. Suite.", "fr") == "Extractions, du 12/10/2026 au 02/11/2026, 22 jours extraits"
    assert dms._periode("Une autre forme", "en") == "Une autre forme"
    with pytest.raises(ValueError):
        dms.calculer(classeur_jetes(tmp_path), langue="de")


def test_la_page_du_site_ne_part_pas_dans_l_archive(tmp_path):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "outils"))
    import empaqueter
    (tmp_path / "erc").mkdir()
    for nom in ("dms.py", "dms_gabarit.html", "ERC_DMS.html", "ERC_DMS_site.html", "reglages.json", "reglages_site.json"):
        (tmp_path / "erc" / nom).write_text("x", encoding="utf-8")
    assert [f.name for f in empaqueter.fichiers(tmp_path)] == ["dms.py", "dms_gabarit.html"]
    reels = {f.as_posix() for f in empaqueter.fichiers()}
    assert {"erc/dms.py", "erc/dms_gabarit.html", "tests/test_dms.py"} <= reels
    ignores = (Path(__file__).resolve().parent.parent / ".gitignore").read_text(encoding="utf-8")
    assert "ERC_DMS*.html" in ignores and "reglages*.json" in ignores
