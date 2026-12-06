// Onglet Foot de l'appli NBA : conseils du dépôt sorare-set-foot, gardés dans le même stockage KV (liaison EQUIPES).
//
//   GET  /api/foot             -> { donnees: <conseils chiffrés par le mot de passe de la page> | null, etats: {...} }
//   PUT  /api/foot?compte=X    -> état du plateau du compte X (palier, vies, équipes posées), puis recalcul foot
//
// Même protection que /api/equipes : « Authorization: Bearer <jeton> », jeton tiré du mot de passe de la page ;
// le service ne connaît que son empreinte (secret ECRITURE_EMPREINTE). Les conseils restent chiffrés de bout en bout :
// le passage foot les chiffre, seule la page les déchiffre.

const MAX_OCTETS = 12000;
const DEPOT_FOOT = "Bostonceltic357/sorare-set-foot";

const hex = buf => [...new Uint8Array(buf)].map(b => b.toString(16).padStart(2, "0")).join("");

function egal(a, b) {
  if (a.length !== b.length) return false;
  let d = 0;
  for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return d === 0;
}

const reponse = (corps, statut = 200) => new Response(typeof corps === "string" ? corps : JSON.stringify(corps), {
  status: statut,
  headers: { "content-type": typeof corps === "string" ? "text/plain; charset=utf-8" : "application/json", "cache-control": "no-store" },
});

const texte = (x, max) => typeof x === "string" && x.length <= max;
const entier = (x, min, max) => Number.isInteger(x) && x >= min && x <= max;

function valide(e) {
  if (!e || !entier(e.palier, 1, 6) || !entier(e.vies, 0, 4)) return false;
  if (!Array.isArray(e.posees) || e.posees.length > 4) return false;
  return e.posees.every(p => p && texte(p.id, 40) && texte(p.le || "", 30) && texte(p.texte || "", 300)
    && typeof (p.acquis || 0) === "number" && (p.acquis || 0) >= 0 && (p.acquis || 0) <= 2000
    && Array.isArray(p.joueurs) && p.joueurs.length >= 1 && p.joueurs.length <= 5
    && p.joueurs.every(j => j && texte(j.joueur, 80) && typeof j.bonus === "number" && j.bonus >= 0 && j.bonus <= 1
      && typeof j.capitaine === "boolean"));
}

// Relance du flux Passage du dépôt foot pour ce compte (secret GITHUB_JETON_FOOT : jeton limité au dépôt foot,
// droit « Actions : écriture » seulement). Dépôt public : ces passages ne comptent pas dans le quota du dépôt NBA.
async function relancer(env, compte) {
  if (!env.GITHUB_JETON_FOOT) return { ok: false, raison: "jeton GitHub foot absent de Cloudflare (secret JETON_RELANCE_FOOT du dépôt NBA)" };
  const r = await fetch("https://api.github.com/repos/" + DEPOT_FOOT + "/actions/workflows/passage.yml/dispatches", {
    method: "POST",
    headers: { Authorization: "Bearer " + env.GITHUB_JETON_FOOT, Accept: "application/vnd.github+json",
               "User-Agent": "set-nba-page", "X-GitHub-Api-Version": "2022-11-28", "content-type": "application/json" },
    body: JSON.stringify({ ref: "main", inputs: { compte } }),
  });
  if (r.status === 204) return { ok: true };
  const motifs = { 401: "jeton GitHub foot refusé (expiré ou invalide)", 403: "jeton GitHub foot sans le droit « Actions : écriture »",
                   404: "jeton GitHub foot sans accès au dépôt sorare-set-foot", 422: "GitHub a refusé la demande" };
  return { ok: false, raison: motifs[r.status] || "GitHub a répondu " + r.status };
}

export async function onRequest({ request, env }) {
  if (!env.EQUIPES || !env.ECRITURE_EMPREINTE) return reponse("service non configuré", 503);
  const jeton = (request.headers.get("Authorization") || "").replace(/^Bearer\s+/i, "");
  if (!jeton) return reponse("refusé", 401);
  const empreinte = hex(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(jeton)));
  if (!egal(empreinte, env.ECRITURE_EMPREINTE)) return reponse("refusé", 401);

  if (request.method === "GET") {
    const donnees = JSON.parse((await env.EQUIPES.get("foot:donnees")) || "null");
    const etats = JSON.parse((await env.EQUIPES.get("foot:etats")) || "{}");
    return reponse({ donnees, etats });
  }

  if (request.method === "PUT") {
    const compte = new URL(request.url).searchParams.get("compte") || "";
    if (!/^[\p{L}\p{N} _-]{1,30}$/u.test(compte)) return reponse("compte invalide", 400);
    const corps = await request.text();
    if (corps.length > MAX_OCTETS) return reponse("trop volumineux", 413);
    let etat;
    try { etat = JSON.parse(corps); } catch (e) { return reponse("JSON invalide", 400); }
    if (!valide(etat)) return reponse("état invalide", 400);
    const etats = JSON.parse((await env.EQUIPES.get("foot:etats")) || "{}");
    etats[compte] = { palier: etat.palier, vies: etat.vies, posees: etat.posees, le: new Date().toISOString() };
    await env.EQUIPES.put("foot:etats", JSON.stringify(etats));
    const relance = await relancer(env, compte).catch(e => ({ ok: false, raison: "GitHub injoignable" }));
    await env.EQUIPES.put("foot:relance:derniere", JSON.stringify({ quand: new Date().toISOString(), compte, ...relance }));
    return reponse({ ok: true, compte, recalcul: relance.ok, raison: relance.raison || null });
  }

  return reponse("méthode non permise", 405);
}
