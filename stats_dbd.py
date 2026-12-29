# -*- coding: utf-8 -*-
"""
Statistiques anonymes de Dead by Nightlight.

Le jeu envoie un résumé à la fin de chaque partie dans la variable de demande (☁ rq), avec le préfixe 8. Ce paquet n'est jamais relayé
aux autres joueurs : le serveur le lit, l'écrit dans un fichier (une ligne JSON par partie et par joueur) et s'arrête là.
Le serveur y ajoute ce que lui seul sait : quand une partie en ligne commence et finit, et combien de joueurs l'ont quittée en cours.

Rien de personnel : pas de pseudo, pas d'adresse IP. Chaque joueur est un numéro tiré au hasard et gardé sur son ordinateur.

Le tableau de bord est à l'adresse  https://<serveur>/stats?cle=<STATS_CLE>  (désactivé si la variable STATS_CLE n'est pas réglée).
"""
import html, hmac, json, os, re, time
from collections import Counter, defaultdict

try:
    from zoneinfo import ZoneInfo
    PARIS = ZoneInfo("Europe/Paris")
except Exception:
    PARIS = None

# ------------------------------------------------------------------ noms affichés (tirés du jeu)
TUEURS = ["dahlia", "viltrumite", "mercenaire", "yautja", "muzan", "triangle", "chara", "scientifique"]
NOM_TUEUR = {"dahlia": "L'Assassin", "viltrumite": "Le Viltrumite", "mercenaire": "Le Mercenaire", "yautja": "Le Prédateur",
             "muzan": "Le Démon originel", "triangle": "Le Triangle (Bill)", "chara": "La Détermination (Chara)", "scientifique": "Le Scientifique (Rick)"}
PERKS = ["Tueur à gages", "Extorque", "Plaisir sadique", "Instinct de conquérant", "Prédateur supérieur", "Bras droit de Viltrum", "Aucun témoin",
         "Brutalité gratuite", "Sans retour", "Chasseur patient", "Vision de trophée", "Rituel de chasse", "Sort : Sang du démon", "Séparation forcée",
         "Roi des démons", "Marchand de souvenirs", "Sort : Perception altérée", "Paradoxe", "Sans pitié", "Tu vas passer un sale moment",
         "Au-delà du point de sauvegarde", "Dispositif brouilleur", "L'homme le plus intelligent", "Aucun sens de l'attachement"]
# add-ons : (tueur, premier numéro, nombre) dans la liste du jeu, puis les noms dans l'ordre
ADDONS_PAR_TUEUR = [("dahlia", 27), ("viltrumite", 27), ("mercenaire", 29), ("yautja", 30), ("muzan", 27), ("triangle", 27), ("chara", 27), ("scientifique", 28)]
ADDONS = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "noms_addons.json"), encoding="utf-8"))
TUEUR_ADDON = []
for _t, _n in ADDONS_PAR_TUEUR: TUEUR_ADDON += [_t] * _n
SPERKS = ["Fidèle compagnon", "Hybride", "Instinct de protection", "Souffle calme", "Dans ta face", "Bricoleur", "Départ forcé", "Immunisé",
          "Survivaliste dangereux", "GPS improvisé", "Persistance"]
OBJETS = {0: "Aucun objet"}
for _i in range(1, 6): OBJETS[_i] = "Trousse de soins %d" % _i
for _i in range(6, 10): OBJETS[_i] = "Lampe torche %d" % (_i - 5)
OBJETS.update({10: "Pétard", 11: "Poignard", 12: "GPS"})
for _i in range(13, 18): OBJETS[_i] = "Boîte à outils %d" % (_i - 12)
PERSOS = ["Survivant", "Annie", "Mark", "Tanjiro", "Nezuko", "Ellie", "Joel", "Ford", "Frisk"]
ETATS = ["", "libre", "saut", "casier", "a terre", "saisi", "porte", "crochet", "mort", "sorti", "projete"]
FINS = ["", "massacre", "evasion"]
CARTES = {}          # numéro -> nom ; sinon « Carte N »

# ------------------------------------------------------------------ lecture d'un paquet
# 8 | version(3) | joueur(12) | partie(10) | net solo moi(1+1+1) | carte(2) | durée(4) | gens(1) | fin(1) | tueur(1)
#   | 4 perks (2 chacun) | 3 add-ons (3 chacun) | 4 survivants x [perso(1) objet(2) add-on(2) perks(4) humain début(1) humain fin(1) état(2) crochets(1)]
#   | hôte parti(1)
TAILLE_V100 = 112

def lire_paquet(v):
    if not re.fullmatch(r"8\d+", v) or len(v) != TAILLE_V100: return None
    p = [1]
    def n(w):
        x = int(v[p[0]:p[0] + w]); p[0] += w; return x
    def s(w):
        x = v[p[0]:p[0] + w]; p[0] += w; return x
    r = {"ver": n(3), "pid": s(12), "mid": s(10), "net": n(1), "solo": n(1), "moi": n(1), "carte": n(2), "duree": n(4),
         "gens": n(1), "fin": n(1), "tueur": n(1)}
    r["perks"] = [x for x in (n(2) for _ in range(4)) if 1 <= x <= len(PERKS)]
    r["addons"] = [x for x in (n(3) for _ in range(3)) if 1 <= x <= len(ADDONS)]
    r["surv"] = []
    for _ in range(4):
        r["surv"].append({"perso": n(1), "objet": n(2), "addon": n(2), "perks": n(4), "h0": n(1), "h1": n(1), "etat": n(2), "cro": n(1)})
    r["hote_parti"] = n(1)
    return r


def jour(t):
    import datetime
    if PARIS: return datetime.datetime.fromtimestamp(t, PARIS).strftime("%Y-%m-%d")
    return time.strftime("%Y-%m-%d", time.gmtime(t))


class Stats:
    def __init__(self, chemin, log=print):
        self.chemin = chemin; self.log = log
        if chemin:
            d = os.path.dirname(os.path.abspath(chemin))
            os.makedirs(d, exist_ok=True)

    def ecrire(self, ligne):
        """une ligne de plus dans le fichier ; une erreur d'écriture ne doit jamais gêner les parties"""
        if not self.chemin: return
        try:
            with open(self.chemin, "a", encoding="utf-8") as f: f.write(json.dumps(ligne, ensure_ascii=False) + "\n")
        except Exception as e:
            self.log("stats : écriture impossible :", e)

    def paquet(self, valeur, cle_serveur):
        r = lire_paquet(valeur)
        if r is None:
            self.log("stats : paquet illisible (%d chiffres)" % len(valeur)); return
        t = time.time()
        r.update({"type": "r", "t": int(t), "jour": jour(t)})
        # une partie en ligne a la même clé pour tous ses joueurs (donnée par le serveur) : pas de doublon possible
        r["cle"] = cle_serveur if (cle_serveur and r["net"] in (1, 2)) else "c" + r["pid"] + r["mid"]
        self.ecrire(r)

    def partie_serveur(self, cle, duree, joueurs, departs, interrompue):
        t = time.time()
        self.ecrire({"type": "p", "t": int(t), "jour": jour(t), "cle": cle, "duree": int(duree), "joueurs": joueurs, "departs": departs, "interrompue": interrompue})

    # ------------------------------------------------------------ tableau de bord
    def lignes(self):
        out = []
        if not self.chemin or not os.path.exists(self.chemin): return out
        with open(self.chemin, encoding="utf-8") as f:
            for l in f:
                try: out.append(json.loads(l))
                except Exception: pass
        return out

    def tableau(self, version=None, cle=""):
        L = self.lignes()
        R = [x for x in L if x.get("type") == "r" and (version is None or x.get("ver") == version)]
        P = {x["cle"]: x for x in L if x.get("type") == "p"}
        # une partie = un résumé : celui de l'hôte en ligne (il voit tout), sinon celui du tueur hors ligne, sinon un autre
        rang = lambda x: {1: 0, 0: 1, 2: 2}.get(x["net"], 3) + (0.5 if x["solo"] == 1 else 0)
        parties = {}
        for x in R:
            if x["cle"] not in parties or rang(x) < rang(parties[x["cle"]]): parties[x["cle"]] = x
        M = list(parties.values())
        return page(M, R, P, version, sorted({x.get("ver") for x in L if x.get("type") == "r"}), cle)


def pct(a, b): return "%.0f %%" % (100.0 * a / b) if b else "—"
def moy(a, b, f="%.1f"): return f % (a / b) if b else "—"
def esc(s): return html.escape(str(s))
def nom_carte(n): return CARTES.get(n, "Carte %d" % n)


def tab(titre, entetes, rangs, note=""):
    h = "<h2>%s</h2>" % esc(titre) + ("<p class=note>%s</p>" % esc(note) if note else "")
    h += "<table><tr>" + "".join("<th>%s</th>" % esc(e) for e in entetes) + "</tr>"
    for r in rangs: h += "<tr>" + "".join("<td>%s</td>" % esc(c) for c in r) + "</tr>"
    return h + "</table>"


def morts(x): return sum(1 for s in x["surv"] if 0 < s["etat"] < len(ETATS) and ETATS[s["etat"]] == "mort")
def evades(x): return sum(1 for s in x["surv"] if 0 < s["etat"] < len(ETATS) and ETATS[s["etat"]] == "sorti")
def crochets(x): return sum(s["cro"] for s in x["surv"])
def humains(x): return sum(1 for s in x["surv"] if s["h0"] == 1)
def decos(x): return sum(1 for s in x["surv"] if s["h0"] == 1 and s["h1"] == 0) + (1 if x.get("hote_parti") else 0)
def tueur(x): return TUEURS[x["tueur"] - 1] if 1 <= x["tueur"] <= len(TUEURS) else "?"


def groupe(M, cle):
    g = defaultdict(list)
    for x in M:
        for k in cle(x): g[k].append(x)
    return g


def ligne_bilan(nom, xs, total):
    n = len(xs); k = sum(morts(x) for x in xs); e = sum(evades(x) for x in xs)
    return [nom, n, pct(n, total), pct(k, 4 * n), moy(k, n), moy(e, n), moy(sum(x["gens"] for x in xs), n), moy(sum(crochets(x) for x in xs), n),
            moy(sum(x["duree"] for x in xs) / 60.0, n, "%.1f") + " min"]


ENTETES_BILAN = ["", "Parties", "Part des parties", "Taux d'élimination", "Morts / partie", "Évasions / partie", "Gens réparés / partie", "Accrochages / partie", "Durée moyenne"]


def page(M, R, P, version, versions, cle=""):
    total = len(M)
    css = ("body{font:14px system-ui,sans-serif;margin:24px;background:#111;color:#eee}h1{margin:0 0 4px}h2{margin:28px 0 8px;border-bottom:1px solid #333;padding-bottom:4px}"
           "table{border-collapse:collapse;margin-bottom:8px}td,th{padding:4px 10px;border-bottom:1px solid #2a2a2a;text-align:right}td:first-child,th:first-child{text-align:left;white-space:nowrap}"
           "th{color:#aaa;font-weight:600}.note{color:#999;margin:0 0 6px}.kpi{display:inline-block;margin:0 24px 12px 0}.kpi b{display:block;font-size:22px}a{color:#e66}")
    h = "<!DOCTYPE html><html lang=fr><meta charset=utf-8><meta name=viewport content='width=device-width'><title>Stats Dead by Nightlight</title><style>%s</style>" % css
    h += "<h1>Dead by Nightlight — statistiques</h1><p class=note>Version : %s · Mis à jour %s</p>" % (
        esc("toutes" if version is None else version), esc(time.strftime("%d/%m/%Y %H:%M")))
    if not R:
        return h + "<p>Aucune partie enregistrée pour l'instant.</p>"
    # ---- résumé
    joueurs = {x["pid"] for x in R}
    srv = [p for p in P.values()]
    kpi = [("Parties", total), ("Joueurs uniques", len(joueurs)), ("Parties par joueur", moy(len({(x["pid"], x["cle"]) for x in R}), len(joueurs))),
           ("Taux d'élimination", pct(sum(morts(x) for x in M), 4 * total)), ("Durée moyenne", moy(sum(x["duree"] for x in M) / 60.0, total) + " min"),
           ("Déconnexions / partie", moy(sum(decos(x) for x in M), total, "%.2f")),
           ("Parties en ligne interrompues", "%d sur %d" % (sum(1 for p in srv if p["interrompue"]), len(srv)))]
    h += "".join("<div class=kpi>%s<b>%s</b></div>" % (esc(a), esc(b)) for a, b in kpi)
    # ---- fréquentation
    par_jour = defaultdict(set); premier = {}
    for x in R:
        par_jour[x["jour"]].add(x["pid"]); premier[x["pid"]] = min(premier.get(x["pid"], x["jour"]), x["jour"])
    jours = sorted(par_jour)[-21:]
    h += tab("Joueurs actifs par jour", ["Jour", "Joueurs", "Nouveaux", "Parties"],
             [[j, len(par_jour[j]), sum(1 for p in par_jour[j] if premier[p] == j), len({x["cle"] for x in R if x["jour"] == j})] for j in reversed(jours)])
    import datetime
    def plus(j, n): return (datetime.date.fromisoformat(j) + datetime.timedelta(days=n)).isoformat()
    auj = jour(time.time()); vus = defaultdict(set)
    for x in R: vus[x["pid"]].add(x["jour"])
    ret = []
    for n in (1, 7):
        coh = [p for p, j in premier.items() if plus(j, n) <= auj]
        rev = [p for p in coh if plus(premier[p], n) in vus[p]]
        ret.append(["J+%d" % n, len(coh), len(rev), pct(len(rev), len(coh))])
    h += tab("Taux de retour", ["", "Joueurs concernés", "Revenus ce jour-là", "Taux"], ret,
             "Parmi les joueurs dont la première partie date d'au moins 1 (ou 7) jours : combien ont rejoué exactement 1 (ou 7) jours après.")
    # ---- tueurs et cartes
    g = groupe(M, lambda x: [tueur(x)])
    h += tab("Par tueur", ENTETES_BILAN, [ligne_bilan(NOM_TUEUR.get(k, k), g[k], total) for k in sorted(g, key=lambda k: -len(g[k]))],
             "Taux d'élimination = survivants morts / survivants. Part des parties = taux de sélection du tueur.")
    g = groupe(M, lambda x: [x["carte"]])
    h += tab("Par carte", ENTETES_BILAN, [ligne_bilan(nom_carte(k), g[k], total) for k in sorted(g)])
    g = groupe(M, lambda x: [humains(x)])
    h += tab("Selon le nombre de survivants humains", ENTETES_BILAN, [ligne_bilan("%d humain(s), %d bot(s)" % (k, 4 - k), g[k], total) for k in sorted(g)])
    # ---- perks et add-ons tueur
    g = groupe(M, lambda x: x["perks"])
    h += tab("Perks tueur", ["Perk", "Choisie dans", "Taux de sélection", "Taux d'élimination avec"],
             [[PERKS[k - 1], len(g[k]), pct(len(g[k]), total), pct(sum(morts(x) for x in g[k]), 4 * len(g[k]))] for k in sorted(g, key=lambda k: -len(g[k]))])
    par_t = Counter(tueur(x) for x in M)
    g = groupe(M, lambda x: x["addons"])
    rows = []
    for k in sorted(g, key=lambda k: (TUEUR_ADDON[k - 1], -len(g[k]))):
        t = TUEUR_ADDON[k - 1]
        rows.append([ADDONS[k - 1], NOM_TUEUR.get(t, t), len(g[k]), pct(len(g[k]), par_t.get(t, 0)), pct(sum(morts(x) for x in g[k]), 4 * len(g[k]))])
    h += tab("Add-ons tueur", ["Add-on", "Tueur", "Choisi dans", "Taux de sélection (parties de ce tueur)", "Taux d'élimination avec"], rows)
    # ---- survivants
    S = [(s, x) for x in M for s in x["surv"]]
    SH = [(s, x) for s, x in S if s["h0"] == 1]
    def bloc(titre, cles, nom, sous):
        g = defaultdict(list)
        for s, x in sous:
            for k in cles(s): g[k].append(s)
        n = len(sous)
        return tab(titre, ["", "Survivants", "Taux de sélection", "Taux d'évasion"],
                   [[nom(k), len(g[k]), pct(len(g[k]), n), pct(sum(1 for s in g[k] if 0 < s["etat"] < len(ETATS) and ETATS[s["etat"]] == "sorti"), len(g[k]))]
                    for k in sorted(g, key=lambda k: -len(g[k]))], "Survivants humains seulement (%d)." % n)
    h += bloc("Perks survivant", lambda s: [i for i in range(len(SPERKS)) if (s["perks"] >> i) & 1], lambda i: SPERKS[i], SH)
    h += bloc("Objets", lambda s: [s["objet"]], lambda i: OBJETS.get(i, "Objet %d" % i), SH)
    h += bloc("Personnages", lambda s: [s["perso"]], lambda i: PERSOS[i] if 0 <= i < len(PERSOS) else "Perso %d" % i, SH)
    if len(versions) > 1:
        h += "<h2>Versions</h2><p>" + " · ".join("<a href='?cle=%s&v=%s'>%s</a>" % (esc(cle), v, v) for v in versions) + "</p>"
    return h
