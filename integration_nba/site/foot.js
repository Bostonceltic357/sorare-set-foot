// Onglet Foot de l'appli NBA : conseils du Set foot (dépôt sorare-set-foot), lus chiffrés par /api/foot.
// Utilise les outils de index.html (el, pct, nb, fmt, memo, jourHeure, rangeeCartes, jetonEcriture, dechiffrer, flash).
// L'outil ne pose aucune équipe : la page dit quoi poser, tu poses toi-même dans Sorare.
"use strict";

// Chargé avant le script de index.html : rien ici n'appelle ses outils avant le premier affichage.
const lu = cle => { try { return JSON.parse(localStorage.getItem(cle) || "null"); } catch (e) { return null; } };
let SPORT = lu("sport") || "nba";
let F = null, FETATS = {}, fCompte = lu("onglet-foot") || 0, fMessage = "", fCharge = false;
const CIBLES_FOOT = { 1: 260, 2: 300, 3: 360, 4: 400, 5: 440, 6: 480 };
const LOTS_FOOT = { 1: "", 2: "", 3: "", 4: "", 5: "100 €", 6: "1 000 €" };

(function styleFoot() {
  const s = document.createElement("style");
  s.textContent = `
.sports { display: grid; grid-template-columns: 1fr 1fr; gap: 4px; margin-top: 8px; }
.sports button { min-height: 36px; border: 1px solid rgba(255,255,255,.12); border-radius: 10px; background: transparent; color: var(--doux); font-weight: 750; }
.sports button[aria-pressed="true"] { background: rgba(124,92,255,.25); color: #fff; border-color: var(--violet); }
.tab-foot { width: 100%; border-collapse: collapse; font-size: 12px; margin-top: 8px; }
.tab-foot td, .tab-foot th { padding: 4px 3px; border-bottom: 1px solid rgba(255,255,255,.08); text-align: left; vertical-align: top; }
.tab-foot th { color: var(--doux); font-weight: 600; }
.foot-chance { font-size: 22px; font-weight: 800; }
.foot-ligne { display: flex; justify-content: space-between; gap: 8px; align-items: baseline; }`;
  document.head.appendChild(s);
})();

function barreSports() {
  let b = document.getElementById("sports");
  if (!b) {
    b = el("div", "sports"); b.id = "sports";
    const o = document.getElementById("onglets"); o.parentNode.insertBefore(b, o);
  }
  b.replaceChildren();
  [["nba", "🏀 NBA"], ["foot", "⚽ Foot"]].forEach(([s, t]) => {
    const x = el("button", "", t); x.setAttribute("aria-pressed", SPORT === s);
    x.onclick = async () => {
      const m = document.getElementById("maj");
      if (s === "nba" && m.dataset.nba) { m.textContent = m.dataset.nba; m.classList.toggle("vieux", m.dataset.nbaVieux === "1"); }
      SPORT = s; memo("sport", s); if (s === "foot" && !fCharge) await chargerFoot(); afficher(); window.scrollTo({ top: 0 });
    };
    b.appendChild(x);
  });
}

async function chargerFoot() {
  fCharge = true; fMessage = "";
  const jeton = await jetonEcriture();
  if (!jeton) { fMessage = "Mot de passe absent sur cet appareil."; return; }
  try {
    const r = await fetch("api/foot", { headers: { Authorization: "Bearer " + jeton }, cache: "no-store" });
    if (!r.ok || !(r.headers.get("content-type") || "").includes("json")) {
      fMessage = r.status === 401 ? "Mot de passe refusé." : "Service foot indisponible (" + r.status + ")."; return;
    }
    const rep = await r.json();
    FETATS = rep.etats || {};
    F = rep.donnees ? await dechiffrer(rep.donnees, memo("motdepasse")) : null;
    if (!F) fMessage = "Pas encore de calcul foot : il arrivera au prochain passage du dépôt foot.";
    if (F && fCompte >= F.comptes.length) fCompte = 0;
  } catch (e) { fMessage = "Lecture des conseils foot impossible."; }
}

async function enregistrerFoot(alias, etat) {
  const jeton = await jetonEcriture();
  if (!jeton) throw new Error("mot de passe absent");
  const r = await fetch("api/foot?compte=" + encodeURIComponent(alias), {
    method: "PUT", headers: { Authorization: "Bearer " + jeton, "content-type": "application/json" }, body: JSON.stringify(etat) });
  if (!r.ok) throw new Error(r.status === 401 ? "mot de passe refusé" : "erreur " + r.status);
  FETATS[alias] = etat;
  const rep = await r.json().catch(() => ({}));
  flash = rep.recalcul ? "✓ Enregistré. Recalcul foot lancé pour " + alias + " : environ 4 min, puis recharge la page."
                       : "✓ Enregistré. " + (rep.raison ? "⚠️ Recalcul non lancé : " + rep.raison + ". " : "") + "Pris en compte au prochain passage.";
}

function etatFoot(c) {
  const e = FETATS[c.alias];
  return { palier: (e && e.palier) || c.palier || 1, vies: e ? e.vies : (c.vies || 4), posees: (e && e.posees) || [] };
}

const court = slug => slug.split("-")[0].replace(/^./, x => x.toUpperCase());

function compoFoot(c, e, titre, posable) {
  const p = el("div", "panneau");
  const h = el("div", "foot-ligne");
  h.appendChild(el("b", "", titre));
  h.appendChild(el("span", "foot-chance", pct(e.chance)));
  p.appendChild(h);
  p.appendChild(el("div", "note", "Total moyen " + nb(e.moyenne) + " · premier match " + jourHeure(e.debut).jour + " " + jourHeure(e.debut).heure
    + " · fin " + jourHeure(e.fin).jour + " " + jourHeure(e.fin).heure));
  p.appendChild(rangeeCartes(e.joueurs.map(j => ({ nom: j.nom, bonus: 1 + j.bonus, date: j.date, points: j.projete })),
                             { nom: true, projete: true }));
  const t = el("table", "tab-foot");
  const tete = el("tr"); ["Joueur", "Match", "Adv.", "Titu.", "Proj.", "75+"].forEach(x => tete.appendChild(el("th", "", x))); t.appendChild(tete);
  e.joueurs.forEach(j => {
    const r = el("tr");
    r.appendChild(el("td", "", j.nom + (j.capitaine ? " (C)" : "") + " · " + j.edition));
    r.appendChild(el("td", "", court(j.dom) + "–" + court(j.ext) + " · " + (j.lieu === "domicile" ? "dom." : "ext.")
      + (j.p_victoire !== null ? " · V " + Math.round(100 * j.p_victoire) + " %" : "")));
    r.appendChild(el("td", "", j.adversaire));
    r.appendChild(el("td", "", j.titulaire));
    r.appendChild(el("td", "", nb(j.projete)));
    r.appendChild(el("td", "", Math.round(100 * j.p75) + " %"));
    t.appendChild(r);
  });
  p.appendChild(t);
  if (posable) {
    const b = el("button", "bouton plein", "✓ Je l'ai posée dans Sorare");
    b.onclick = async () => {
      const s = etatFoot(c);
      const posee = { id: Date.now().toString(36), le: new Date().toISOString(), acquis: 0,
                      texte: e.joueurs.map(j => j.nom + (j.capitaine ? "*" : "")).join(", "),
                      joueurs: e.joueurs.map(j => ({ joueur: j.joueur, bonus: j.bonus, capitaine: !!j.capitaine })) };
      b.disabled = true;
      try { await enregistrerFoot(c.alias, { palier: s.palier, vies: s.vies, posees: [...s.posees, posee].slice(-4) }); }
      catch (x) { flash = "⚠️ Non enregistré : " + x.message; }
      afficher();
    };
    p.appendChild(b);
  }
  return p;
}

function choixEtatFoot(c, s) {
  const d = el("details"); d.appendChild(el("summary", "", "🎚️ Palier " + s.palier + " · " + s.vies + " vie" + (s.vies > 1 ? "s" : "") + " — changer"));
  const changer = async (palier, vies) => {
    try { await enregistrerFoot(c.alias, { palier, vies, posees: palier === s.palier ? s.posees : [] }); }
    catch (x) { flash = "⚠️ Non enregistré : " + x.message; }
    afficher();
  };
  d.appendChild(el("div", "etiquette", "Palier"));
  const cp = el("div", "choix");
  [1, 2, 3, 4, 5, 6].forEach(x => { const b = el("button", "", String(x)); b.setAttribute("aria-pressed", x === s.palier); b.onclick = () => changer(x, s.vies); cp.appendChild(b); });
  d.appendChild(cp); d.appendChild(el("div", "etiquette", "Vies (équipes posées comprises)"));
  const cv = el("div", "choix vies");
  [1, 2, 3, 4].forEach(x => { const b = el("button", "", String(x)); b.setAttribute("aria-pressed", x === s.vies); b.onclick = () => changer(s.palier, x); cv.appendChild(b); });
  d.appendChild(cv);
  return d;
}

function afficherFoot() {
  barreSports();
  const ong = document.getElementById("onglets"); ong.replaceChildren();
  const z = document.getElementById("vue"); z.replaceChildren();
  if (flash) { z.appendChild(el("div", "note", flash)); flash = ""; }
  if (!F) { z.appendChild(el("div", "vide", fMessage || "Chargement…")); return; }
  const quand = new Date(F.calcule_le), age = (Date.now() - quand) / 36e5, maj = document.getElementById("maj");
  if (!maj.textContent.startsWith("foot") && !maj.textContent.startsWith("⚠️ foot")) {   // heure NBA gardée pour le retour
    maj.dataset.nba = maj.textContent; maj.dataset.nbaVieux = maj.classList.contains("vieux") ? "1" : "0";
  }
  maj.classList.toggle("vieux", age > 12);
  maj.textContent = (age > 12 ? "⚠️ " : "") + "foot maj " + fmt({ weekday: "short", hour: "2-digit", minute: "2-digit" }).format(quand);
  F.comptes.forEach((c, i) => {
    const b = el("button", "", c.alias); b.setAttribute("role", "tab"); b.setAttribute("aria-selected", i === fCompte);
    b.onclick = () => { fCompte = i; memo("onglet-foot", i); afficher(); window.scrollTo({ top: 0 }); };
    ong.appendChild(b);
  });
  const c = F.comptes[fCompte], s = etatFoot(c);

  const sc = el("div", "scene");
  sc.appendChild(el("div", "badge-mode", "⚽ Set Foot · Arcade"));
  const cons = el("div", "consigne"); cons.appendChild(document.createTextNode("Compose une équipe qui dépasse les "));
  cons.appendChild(el("b", "", "◆ " + CIBLES_FOOT[s.palier] + " pts")); sc.appendChild(cons);
  sc.appendChild(el("div", "coeurs", "💚".repeat(Math.max(0, s.vies - s.posees.length)) + "⏳".repeat(Math.min(s.posees.length, s.vies))));
  if (LOTS_FOOT[s.palier]) sc.appendChild(el("div", "note", "Récompense du palier : " + LOTS_FOOT[s.palier]));
  z.appendChild(sc);
  z.appendChild(choixEtatFoot(c, s));
  if (!FETATS[c.alias]) z.appendChild(el("div", "alerte", "Choisis ton palier et tes vies ci-dessus : le calcul utilise sinon l'état par défaut (palier 1, 4 vies)."));
  if (c.palier !== s.palier || c.vies !== s.vies) z.appendChild(el("div", "note", "Calcul fait pour le palier " + c.palier + " avec " + c.vies + " vie(s) : le recalcul pour ton nouvel état est en route."));

  if (c.erreur) { const a = el("div", "alerte"); a.appendChild(el("b", "", "⚠️ Calcul en échec pour ce compte")); a.appendChild(el("div", "", c.erreur)); z.appendChild(a); return; }

  const d = el("div", "panneau");
  d.appendChild(el("div", "titre-centre", (c.decision.type === "poser" ? "✅ " : "⏸️ ") + c.decision.titre));
  d.appendChild(el("div", "note", c.decision.texte));
  if (c.valeur_jouer !== null && c.valeur_jouer !== undefined)
    d.appendChild(el("div", "note", "Valeur espérée d'ici la fin du set : " + nb(c.valeur_attendre, 1) + " € en attendant, " + nb(c.valeur_jouer, 1) + " € en posant maintenant."));
  z.appendChild(d);
  (c.decision.equipes || []).forEach((e, k) => z.appendChild(compoFoot(c, e, "Équipe à poser " + (k + 1), true)));

  // Équipes posées : chance de passer d'après le dernier calcul
  if (s.posees.length) {
    const p = el("div", "panneau"); p.appendChild(el("div", "titre-centre", "Mes équipes posées"));
    s.posees.forEach(x => {
      const calc = (c.posees || []).find(y => y.id === x.id);
      const l = el("div", "foot-ligne"); l.appendChild(el("span", "", x.texte));
      l.appendChild(el("b", "", calc ? pct(calc.chance) : "au prochain calcul")); p.appendChild(l);
      const r = el("button", "lien-texte", "Retirer (équipe terminée ou défaite)");
      r.onclick = async () => {
        try { await enregistrerFoot(c.alias, { palier: s.palier, vies: s.vies, posees: s.posees.filter(y => y.id !== x.id) }); }
        catch (e) { flash = "⚠️ Non enregistré : " + e.message; }
        afficher();
      };
      p.appendChild(r);
    });
    z.appendChild(p);
  }

  z.appendChild(el("div", "titre-centre", "Mes meilleures compos pour " + CIBLES_FOOT[c.palier] + " pts"));
  (c.compos || []).forEach((e, k) => z.appendChild(compoFoot(c, e, "Compo " + (k + 1), true)));

  if ((c.creneaux || []).length) {
    const p = el("div", "panneau"); p.appendChild(el("div", "titre-centre", "Meilleure chance par créneau"));
    const t = el("table", "tab-foot"); const tete = el("tr");
    ["Créneau", "Seul", "Sur plusieurs"].forEach(x => tete.appendChild(el("th", "", x))); t.appendChild(tete);
    c.creneaux.forEach(x => {
      const r = el("tr"); const j = jourHeure(x.date);
      r.appendChild(el("td", "", j.jour + " " + j.heure)); r.appendChild(el("td", "", pct(x.seul))); r.appendChild(el("td", "", pct(x.plusieurs)));
      t.appendChild(r);
    });
    p.appendChild(t); z.appendChild(p);
  }
  z.appendChild(el("div", "note", "Galerie lue " + (c.galerie_lue_le ? fmt({ weekday: "short", hour: "2-digit", minute: "2-digit" }).format(new Date(c.galerie_lue_le)) : "?")
    + " (" + c.cartes + " cartes). Joueurs retenus : titulaires officiels ou au moins 85 % de chances (70 % au-delà de 48 h). L'outil ne pose rien dans Sorare."));
  const a = el("a", "lien", "Ouvrir Sorare"); a.href = "https://sorare.com/fr/football"; a.rel = "noopener"; z.appendChild(a);
}
