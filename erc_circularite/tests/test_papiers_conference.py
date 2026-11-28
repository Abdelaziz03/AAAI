"""Les deux brouillons de conférence (papier/kdd, papier/icaps) : ils compilent, tiennent dans la limite de pages,
n'emploient que des macros et des références qui existent, ne montrent une valeur de l'étude de cas que signalée
comme démonstration, et respectent la règle d'anonymat de leur conférence."""
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from erc import papier as P  # noqa: E402

PAPIER = Path(__file__).resolve().parent.parent / "papier"
SOURCES = {"kdd": ["document.tex", "annexe.tex"], "icaps": ["document.tex", "supplement_document.tex"]}
LATEX = bool(shutil.which("pdflatex") and shutil.which("bibtex"))


def texte(papier: str) -> str:
    return "\n".join((PAPIER / papier / f).read_text(encoding="utf-8") for f in SOURCES[papier])


def sans_commentaires(t: str) -> str:
    return "\n".join(re.sub(r"(?<!\\)%.*", "", ligne) for ligne in t.splitlines())


@pytest.mark.parametrize("papier", ["kdd", "icaps"])
def test_macros_tableaux_figures_et_references_existent(papier):
    t = sans_commentaires(texte(papier))
    definies = set(re.findall(r"\\newcommand\{\\(\w+)\}", (PAPIER / "genere" / "macros.tex").read_text(encoding="utf-8")))
    employees = set(re.findall(r"\\((?:Syn|Cas|Cout|Seuil|Donnees|Echelle|Env)[A-Za-z]+)", t))
    assert employees and not employees - definies, sorted(employees - definies)
    for corps in set(re.findall(r"\\corps\{(\w+)\}", t)):
        assert (PAPIER / "genere" / f"{corps}.tex").is_file(), corps
    for figure in set(re.findall(r"\\genere/(fig_\w+\.pdf)", t)):
        assert (PAPIER / "genere" / figure).is_file(), figure
    cles = set(re.findall(r"@\w+\{(\w+),", (PAPIER / papier / "references.bib").read_text(encoding="utf-8")))
    citees = {c.strip() for groupe in re.findall(r"\\cite[tp]?\*?(?:\[[^\]]*\])*\{([^}]+)\}", t) for c in groupe.split(",")}
    assert len(citees) >= 25 and not citees - cles, sorted(citees - cles)


@pytest.mark.parametrize("papier", ["kdd", "icaps"])
def test_rien_n_est_presente_comme_un_resultat_de_terrain(papier):
    """Les valeurs de l'étude de cas ne paraissent que dans un tableau signalé « démonstration », le papier dit que le
    système n'a pas tourné sur les données du site, et ce qui attend ces données est marqué."""
    t = sans_commentaires(texte(papier))
    assert "\\apres{" in t and "synthetic" in t.lower()
    assert re.search(r"has not (yet )?run on", t)
    for bloc in re.findall(r"\\begin\{table\*?\}.*?\\end\{table\*?\}", t, flags=re.S):
        if re.search(r"\\Cas[A-Z]", bloc) or "t_cas_" in bloc:
            assert "\\demo" in bloc, bloc[:200]
    hors_tableaux = re.sub(r"\\begin\{table\*?\}.*?\\end\{table\*?\}", "", t, flags=re.S)
    assert not re.search(r"\\Cas[A-Z]", hors_tableaux)          # aucune valeur de l'étude de cas dans une phrase
    for interdit in ("we deployed", "in production", "users reported", "TODO", "FRU-", "P-10"):
        assert interdit not in t


def test_anonymat_selon_la_conference():
    kdd = sans_commentaires((PAPIER / "kdd" / "document.tex").read_text(encoding="utf-8"))
    assert "sigconf,review" in kdd and "anonymous" not in kdd.split("\\begin{document}")[0]       # piste à simple aveugle
    assert "[Author 1]" in kdd and "[Organisation]" in kdd
    assert "Generative AI usage" in kdd                                                             # déclaration demandée par l'ACM
    icaps = sans_commentaires((PAPIER / "icaps" / "document.tex").read_text(encoding="utf-8"))
    assert "\\author{Anonymous submission}" in icaps and "\\affiliation" not in icaps
    assert "acknowledg" not in icaps.lower()


@pytest.mark.skipif(not LATEX, reason="pdflatex ou bibtex absent : compilation non essayée")
@pytest.mark.parametrize("papier, nom, limite", [("kdd", "kdd", 8), ("icaps", "icaps", 8)])
def test_compile_et_tient_dans_la_limite(tmp_path, papier, nom, limite):
    d = tmp_path / "papier"
    shutil.copytree(PAPIER, d, ignore=shutil.ignore_patterns("*.pdf", "*.zip", "site", "*.aux", "*.log", "*.out", "*.blg"))
    dossier = d / papier
    latex = ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", nom + ".tex"]
    for commande in (latex, ["bibtex", nom], latex, latex):
        r = subprocess.run(commande, cwd=dossier, capture_output=True, text=True, errors="replace")
        assert r.returncode == 0, r.stdout[-1500:]
    journal = (dossier / (nom + ".log")).read_text(encoding="utf-8", errors="replace")
    assert "undefined" not in journal.replace("\n", "")         # ni référence ni citation indéfinie
    pages = P.pages_de(dossier, nom)
    assert pages["contenu"] is not None and pages["contenu"] <= limite, pages
    assert pages["total"] >= pages["contenu"]


@pytest.mark.skipif(not LATEX, reason="pdflatex ou bibtex absent : compilation non essayée")
def test_supplement_icaps_compile(tmp_path):
    d = tmp_path / "papier"
    shutil.copytree(PAPIER, d, ignore=shutil.ignore_patterns("*.pdf", "*.zip", "site", "*.aux", "*.log", "*.out", "*.blg"))
    pdf = P.compiler(d, papier="icaps_supplement")
    assert pdf is not None and pdf.name == "supplement.pdf" and pdf.stat().st_size > 50_000


@pytest.mark.parametrize("papier", ["kdd", "icaps"])
def test_archive_overleaf_du_papier(tmp_path, papier):
    """L'archive pour Overleaf porte le texte, la bibliographie, les définitions communes et les chiffres, et son
    document se compile seul, à plat."""
    d = tmp_path / "papier"
    shutil.copytree(PAPIER, d, ignore=shutil.ignore_patterns("*.pdf", "*.zip", "site", "*.aux", "*.log", "*.out", "*.blg"))
    (d / "genere").mkdir(exist_ok=True)
    for f in (PAPIER / "genere").iterdir():                     # les figures PDF ont été écartées par la copie
        shutil.copy(f, d / "genere" / f.name)
    archive = P.archive_overleaf(d, demo=True, papier=papier)
    assert archive.name == {"kdd": "KDD_Overleaf.zip", "icaps": "ICAPS_Overleaf.zip"}[papier]
    with zipfile.ZipFile(archive) as z:
        noms = set(z.namelist())
        z.extractall(tmp_path / "overleaf")
        assert {"document.tex", "commun.tex", "references.bib", "genere/macros.tex", "LISEZ-MOI.txt"} <= noms
        assert not [n for n in noms if n.startswith("site/") or n.endswith("_site.tex") or n in ("kdd.tex", "icaps.tex", "supplement.tex")]
        assert "{../" not in z.read("document.tex").decode("utf-8") and "{../" not in z.read("commun.tex").decode("utf-8")
    if not LATEX:
        pytest.skip("pdflatex ou bibtex absent : compilation de l'archive non essayée")
    o = tmp_path / "overleaf"
    for commande in (["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "document.tex"], ["bibtex", "document"],
                     ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "document.tex"]):
        r = subprocess.run(commande, cwd=o, capture_output=True, text=True, errors="replace")
        assert r.returncode == 0, r.stdout[-1500:]
    assert (o / "document.pdf").stat().st_size > 100_000


def test_environnement_et_registre_des_papiers():
    e = P.environnement()
    assert {"python", "systeme", "processeur", "coeurs", "numpy", "pandas", "scipy"} <= set(e) and e["python"].count(".") == 2
    assert P._latex("a_b 50% x&y") == r"a\_b 50\% x\&y"
    assert P.nom_du_manuscrit(True, "kdd") == "kdd" and P.nom_du_manuscrit(False, "icaps") == "icaps_site"
    assert P.nom_du_manuscrit(False, "icaps_supplement") == "supplement_site" and P.nom_du_manuscrit(True) == "manuscrit"
    ignores = (PAPIER.parent / ".gitignore").read_text(encoding="utf-8")
    assert "/papier/*/*_site.pdf" in ignores and "/papier/*_Overleaf_site.zip" in ignores
