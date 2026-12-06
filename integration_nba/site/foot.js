// Onglet Foot de l'appli NBA : conseils du Set foot (dépôt sorare-set-foot), lus chiffrés par /api/foot.
// Le foot utilise exactement les écrans du NBA (le plan, « À faire », « Mes équipes », composer une équipe) : on
// bascule simplement les données (D), les équipes saisies (SAISIES) et le service d'enregistrement.
// Seule la composition à la main diffère : postes (1 gardien, 1 défenseur, 1 milieu, 1 attaquant, 1 au choix hors
// gardien) et capitaine (+50 %) au lieu du budget d'étoiles.
// L'outil ne pose aucune équipe : la page dit quoi poser, tu poses toi-même dans Sorare.
"use strict";

// Chargé avant le script de index.html : rien ici n'appelle ses outils avant le premier affichage.
let SPORT = "nba";                     // le dernier sport choisi (memo « sport ») est rouvert après le chargement NBA
let premierDemarrage = false;
const ETAT_SPORT = { nba: null, foot: null };   // données et réglages de l'autre sport, gardés pendant la bascule
let fMessage = "";

(function styleFoot() {
  const s = document.createElement("style");
  s.textContent = `
.sports { display: grid; grid-template-columns: 1fr 1fr; gap: 4px; margin-top: 8px; }
.sports button { min-height: 36px; border: 1px solid rgba(255,255,255,.12); border-radius: 10px; background: transparent; color: var(--doux); font-weight: 750; }
.sports button[aria-pressed="true"] { background: rgba(124,92,255,.25); color: #fff; border-color: var(--violet); }
.visuel .capitaine { position: absolute; top: 4px; left: 4px; width: 20px; height: 20px; border-radius: 50%; background: #f5c542; color: #1a1400;
  font-size: 11px; font-weight: 900; display: grid; place-items: center; box-shadow: 0 1px 3px rgba(0,0,0,.5); }
.visuel .poste { position: absolute; top: 4px; right: 4px; padding: 1px 5px; border-radius: 6px; background: rgba(0,0,0,.6); color: #fff; font-size: 10px; font-weight: 800; }
.choix-capitaine { display: flex; flex-wrap: wrap; gap: 4px; margin: 6px 0; align-items: center; }
.choix-capitaine button { min-height: 30px; padding: 0 8px; border: 1px solid rgba(255,255,255,.15); border-radius: 8px; background: transparent; color: var(--doux); font-weight: 700; }
.choix-capitaine button[aria-pressed="true"] { background: #f5c542; color: #1a1400; border-color: #f5c542; }`;
  document.head.appendChild(s);
})();

// ---------- Ce qui change d'un sport à l'autre ----------
const serviceEquipes = () => SPORT === "foot" ? "api/foot" : "api/equipes";
const cleRecalcul = () => SPORT === "foot" ? "recalcul-foot" : "recalcul";
const cleEtat = alias => (SPORT === "foot" ? "etat-foot:" : "etat:") + alias;
const ICI = () => SPORT === "foot" ? "maintenant" : "ce soir";
const VEILLE_MIN = () => SPORT === "foot" ? 45 : 30;      // relance avant le premier match (foot : compos officielles)
// Capitaine gardé avec la carte (foot) ; rien d'ajouté au NBA
const avecCapitaine = (o, x) => (x && x.capitaine ? { ...o, capitaine: true } : o);
// Jour du dernier match d'une équipe foot (AAAA-MM-JJ, heure de Paris)
function jourResultat(jour) {
  if (!jour) return "?";
  const auj = new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Paris" }).format(new Date());
  const dem = new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Paris" }).format(new Date(Date.now() + 864e5));
  return jour === auj ? "aujourd'hui" : jour === dem ? "demain" : soirLong(jour);
}
const composer = (c, fait, remplace) => SPORT === "foot" ? ouvrirSelectionFoot(c, fait, remplace) : ouvrirSelection(c, fait, remplace);

function barreSports() {
  let b = document.getElementById("sports");
  if (!b) {
    b = el("div", "sports"); b.id = "sports";
    const o = document.getElementById("onglets"); o.parentNode.insertBefore(b, o);
  }
  b.replaceChildren();
  [["nba", "🏀 NBA"], ["foot", "⚽ Foot"]].forEach(([s, t]) => {
    const x = el("button", "", t); x.setAttribute("aria-pressed", SPORT === s);
    x.onclick = () => allerSport(s);
    b.appendChild(x);
  });
}

function majHeure() {
  const m = document.getElementById("maj");
  if (!D || !D.comptes || !D.comptes.length) { m.textContent = SPORT === "foot" ? "foot…" : "Chargement…"; return; }
  const quandCalc = new Date(Math.min(...D.comptes.map(c => Date.parse(c.calcule_le || D.calcule_le)))), age = (Date.now() - quandCalc) / 36e5;
  m.textContent = (age > 12 ? "⚠️ " : "") + (SPORT === "foot" ? "foot " : "") + "maj " + fmt({ weekday: "short", hour: "2-digit", minute: "2-digit" }).format(quandCalc);
  m.classList.toggle("vieux", age > 12);
}

async function allerSport(s) {
  if (s === SPORT) return;
  clearTimeout(minuterie);
  ETAT_SPORT[SPORT] = { D, compte, SAISIES, SERVICE, etatChoisi };
  SPORT = s; memo("sport", s);
  const e = ETAT_SPORT[s];
  if (e) ({ D, compte, SAISIES, SERVICE, etatChoisi } = e);
  else { D = null; compte = 0; SAISIES = null; SERVICE = "inconnu"; etatChoisi = {}; }
  window.scrollTo({ top: 0 });
  majHeure(); afficher(); bandeauRecalcul();
  if (s === "foot" && !e) await chargerFoot();
  if (memo(cleRecalcul())) surveiller();
}

// ---------- Données foot ----------
let equipesLues = null;                 // équipes saisies renvoyées avec les conseils par /api/foot
async function lireDonneesFoot() {
  // En local (aperçu), les données sont en clair ; en ligne, /api/foot les rend chiffrées
  try {
    const clair = await fetch("donnees-foot.json", { cache: "no-store" });
    if (clair.ok && (clair.headers.get("content-type") || "").includes("json")) { equipesLues = null; return clair.json(); }
  } catch (e) { /* en ligne : pas de fichier en clair */ }
  const jeton = await jetonEcriture();
  if (!jeton) { fMessage = "Mot de passe absent sur cet appareil."; return null; }
  const r = await fetch("api/foot", { headers: { Authorization: "Bearer " + jeton }, cache: "no-store" });
  if (!r.ok || !(r.headers.get("content-type") || "").includes("json")) {
    fMessage = r.status === 401 ? "Mot de passe refusé." : "Service foot indisponible (" + r.status + ")."; return null;
  }
  const rep = await r.json();
  equipesLues = rep.equipes || {};
  if (!rep.donnees) { fMessage = "Pas encore de calcul foot : il arrivera au prochain passage du dépôt foot."; return null; }
  return dechiffrer(rep.donnees, memo("motdepasse"));
}
async function lireSaisiesFoot() {
  if (equipesLues) { SAISIES = equipesLues; SERVICE = "ok"; equipesLues = null; return; }
  const jeton = await jetonEcriture();
  if (!jeton) { SERVICE = "absent"; return; }
  try {
    const r = await fetch("api/foot", { headers: { Authorization: "Bearer " + jeton }, cache: "no-store" });
    if (r.status === 401) { SERVICE = "refuse"; return; }
    if (!r.ok || !(r.headers.get("content-type") || "").includes("json")) { SERVICE = "absent"; return; }
    SAISIES = (await r.json()).equipes || {}; SERVICE = "ok";
  } catch (e) { SERVICE = "absent"; }
}
async function chargerFoot() {
  fMessage = "";
  let d = null;
  try { d = await lireDonneesFoot(); } catch (e) { fMessage = "Lecture des conseils foot impossible."; }
  if (SPORT !== "foot") return;
  if (!d) { afficher(); return; }
  await demarrerFoot(d);
}
async function demarrerFoot(d) {
  D = d;
  etatChoisi = {};
  D.comptes.forEach(c => { const s = memo("etat-foot:" + c.alias); if (s && (c.plans || {})[s.palier + "-" + s.vies]) etatChoisi[c.alias] = s; });
  const o = memo("onglet-foot"); compte = o !== null && o < D.comptes.length ? o : 0;
  const message = flash;
  majHeure(); afficher();
  await lireSaisiesFoot();
  flash = message;
  afficher(); bandeauRecalcul();
}
function afficherSansDonnees() {
  document.getElementById("onglets").replaceChildren();
  const z = document.getElementById("vue"); z.replaceChildren();
  z.appendChild(el("div", "vide", fMessage || "Chargement…"));
}

// ---------- Composer une équipe foot avec sa galerie ----------
function compoValide(prises) {
  const n = k => prises.filter(x => x.poste === k).length;
  if (prises.length !== 5) return "5 joueurs";
  if (n("G") !== 1) return "1 gardien";
  if (!n("D") || !n("M") || !n("A")) return "au moins 1 défenseur, 1 milieu et 1 attaquant";
  if (!prises.some(x => x.capitaine)) return "choisir le capitaine";
  return "";
}
function ouvrirSelectionFoot(c, fait, remplace) {
  const galerie = c.galerie || [], prises = [];
  const engagees = {};
  equipesBloquantes(c).forEach(e => e.cartes.forEach(x => { const k = x.joueur + "|" + x.edition; engagees[k] = (engagees[k] || 0) + 1; }));
  let filtre = "", bonusSeul = false, poste = "";
  const v = el("div", "voile");
  const barre = el("div", "barre"); barre.appendChild(el("h3", "", "Compose ton équipe")); const compteur = el("div", "compteur"); barre.appendChild(compteur); v.appendChild(barre);
  const choisies = el("div", "choisies"); v.appendChild(choisies);
  const cap = el("div", "choix-capitaine"); v.appendChild(cap);
  const rech = el("input"); rech.type = "search"; rech.placeholder = "Rechercher un joueur"; rech.oninput = () => { filtre = rech.value.toLowerCase(); dessiner(); }; v.appendChild(rech);
  const f = el("div", "filtres");
  const filtreBouton = (txt, act) => { const b = el("button", "", txt); b.onclick = () => { act(b); dessiner(); }; f.appendChild(b); return b; };
  filtreBouton("✨ Bonus", b => { bonusSeul = !bonusSeul; b.setAttribute("aria-pressed", bonusSeul); });
  const boutonsPoste = [];
  [["", "Tous"], ["G", "G"], ["D", "D"], ["M", "M"], ["A", "A"]].forEach(([k, t]) => {
    const b = filtreBouton(t, () => { poste = k; boutonsPoste.forEach(x => x.setAttribute("aria-pressed", x === b)); }); boutonsPoste.push(b);
  });
  boutonsPoste[0].setAttribute("aria-pressed", true);
  v.appendChild(f);
  // Chaque carte compte sur le prochain match de son équipe après l'engagement : « maintenant », ou un jour passé
  // (8 h à Paris) pour une équipe faite plus tôt dans Sorare
  let engagee = null;
  const jours = el("div", "filtres"); jours.appendChild(el("span", "compteur", "Engagée :"));
  const boutonsJour = [];
  const auj = new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Paris" }).format(new Date());
  const decaler = (j, n) => new Date(Date.parse(j + "T12:00:00Z") + n * 864e5).toISOString().slice(0, 10);
  const nomJour = j => fmt({ weekday: "short", day: "numeric" }).format(new Date(j + "T12:00:00Z"));
  const choix = [[null, "maintenant"]];
  for (let n = 0; n <= 4; n++) { const j = decaler(auj, -n); choix.push([j, (n === 0 ? "ce matin" : nomJour(j)) + " · 8 h"]); }
  choix.forEach(([n, txt]) => {
    const b = el("button", "", txt); b.setAttribute("aria-pressed", n === null);
    b.onclick = () => { engagee = n; boutonsJour.forEach(x => x.setAttribute("aria-pressed", x === b)); dessiner(); };
    boutonsJour.push(b); jours.appendChild(b);
  });
  v.appendChild(jours);
  const dateEngagement = () => engagee === null ? null : engagee + "T07:00:00Z";      // 8 h à Paris (heure d'hiver)
  const grille = el("div", "grille"); v.appendChild(grille);
  const bas = el("div", "bas"); const annuler = el("button", "bouton", "Annuler"); const valider = el("button", "bouton plein", "Enregistrer l'équipe");
  bas.appendChild(annuler); bas.appendChild(valider); v.appendChild(bas);
  annuler.onclick = () => { v.remove(); document.body.style.overflow = ""; };
  valider.onclick = async () => { v.remove(); document.body.style.overflow = ""; await ajouterEquipe(c, prises, dateEngagement(), fait, remplace); };
  const avecPoste = (k, p) => { if (p) k.querySelector(".visuel").appendChild(el("div", "poste", p)); return k; };
  function dessiner() {
    const manque = compoValide(prises);
    compteur.textContent = prises.length + " / 5" + (manque ? " · il faut " + manque : " · prête");
    valider.disabled = !!manque;
    choisies.replaceChildren();
    for (let i = 0; i < 5; i++) {
      if (prises[i]) { const k = avecPoste(carteJeu(prises[i], { score: false, nom: true }), prises[i].poste); k.onclick = () => { prises.splice(i, 1); dessiner(); }; choisies.appendChild(k); }
      else choisies.appendChild(el("div", "vide-case"));
    }
    cap.replaceChildren();
    if (prises.length) {
      cap.appendChild(el("span", "compteur", "Capitaine (+50 %) :"));
      prises.forEach(x => {
        const b = el("button", "", x.nom.split(" ").slice(-1)[0]); b.setAttribute("aria-pressed", !!x.capitaine);
        b.onclick = () => { prises.forEach(y => y.capitaine = y === x); dessiner(); };
        cap.appendChild(b);
      });
    }
    grille.replaceChildren();
    galerie.filter(g => (!filtre || g.nom.toLowerCase().includes(filtre)) && (!bonusSeul || g.bonus > 1) && (!poste || g.poste === poste)).slice(0, 200).forEach(g => {
      const k = avecPoste(carteJeu(g, { nom: true, score: false }), g.poste);
      const cle = g.joueur + "|" + g.edition, dispo = g.nombre - (engagees[cle] || 0);
      if (prises.some(x => x.joueur === g.joueur && x.edition === g.edition)) k.classList.add("prise");
      else if (dispo <= 0) k.classList.add("engagee");
      k.appendChild(el("div", "nom-carte", "L10 " + nb(g.l10) + (dispo <= 0 ? " · en jeu" : "")));
      k.onclick = () => {
        const i = prises.findIndex(x => x.joueur === g.joueur && x.edition === g.edition);
        if (i >= 0) prises.splice(i, 1);
        else if (prises.length < 5 && !prises.some(x => x.joueur === g.joueur)) prises.push({ ...g, capitaine: false });
        dessiner();
      };
      grille.appendChild(k);
    });
  }
  document.body.appendChild(v); document.body.style.overflow = "hidden"; dessiner();
}
