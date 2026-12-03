// Équipes Hot Streak saisies depuis la page, gardées dans Cloudflare KV (liaison EQUIPES).
//
//   GET  /api/equipes            -> { "William": [...], "Martin": [...] }
//   PUT  /api/equipes?compte=X   -> remplace la liste d'équipes du compte X
//
// Toute requête doit porter « Authorization: Bearer <jeton> », où le jeton est tiré du mot de passe de la page
// (PBKDF2, voir equipes.py et index.html). Le service ne connaît que l'empreinte SHA-256 de ce jeton
// (secret ECRITURE_EMPREINTE) : sans le mot de passe, ni lecture ni écriture.

const MAX_EQUIPES = 12;
const MAX_OCTETS = 24000;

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

function valide(equipes) {
  if (!Array.isArray(equipes) || equipes.length > MAX_EQUIPES) return false;
  return equipes.every(e => e && typeof e.id === "string" && e.id.length <= 40 && typeof e.le === "string" && e.le.length <= 30
    && Array.isArray(e.cartes) && e.cartes.length >= 1 && e.cartes.length <= 5
    && e.cartes.every(c => c && typeof c.joueur === "string" && c.joueur.length <= 80 && typeof c.edition === "string"
      && c.edition.length <= 40 && typeof c.bonus === "number" && c.bonus >= 1 && c.bonus <= 2));
}

// Après un enregistrement, relance le robot GitHub pour ce compte (secret GITHUB_JETON : jeton limité au dépôt,
// droit « Actions : écriture » seulement). GitHub ne garde qu'un passage en attente : des enregistrements
// rapprochés ne lancent pas des passages en rafale.
// Renvoie { ok, raison } : la page affiche la raison si le recalcul n'est pas parti (jeton absent, refusé…).
async function relancer(env, compte) {
  if (!env.GITHUB_JETON) return { ok: false, raison: "jeton GitHub absent de Cloudflare (secret JETON_RELANCE du dépôt)" };
  const r = await fetch("https://api.github.com/repos/Bostonceltic357/sorare-set-nba/actions/workflows/passage.yml/dispatches", {
    method: "POST",
    headers: { Authorization: "Bearer " + env.GITHUB_JETON, Accept: "application/vnd.github+json",
               "User-Agent": "set-nba-page", "X-GitHub-Api-Version": "2022-11-28", "content-type": "application/json" },
    body: JSON.stringify({ ref: "main", inputs: { compte } }),
  });
  if (r.status === 204) return { ok: true };
  const motifs = { 401: "jeton GitHub refusé (expiré ou invalide)", 403: "jeton GitHub sans le droit « Actions : écriture »",
                   404: "jeton GitHub sans accès au dépôt sorare-set-nba", 422: "GitHub a refusé la demande" };
  return { ok: false, raison: motifs[r.status] || "GitHub a répondu " + r.status };
}

export async function onRequest({ request, env }) {
  if (!env.EQUIPES || !env.ECRITURE_EMPREINTE) return reponse("service non configuré", 503);
  const jeton = (request.headers.get("Authorization") || "").replace(/^Bearer\s+/i, "");
  if (!jeton) return reponse("refusé", 401);
  const empreinte = hex(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(jeton)));
  if (!egal(empreinte, env.ECRITURE_EMPREINTE)) return reponse("refusé", 401);

  if (request.method === "GET") {
    const tout = {};
    const liste = await env.EQUIPES.list({ prefix: "equipes:" });
    for (const k of liste.keys) tout[k.name.slice("equipes:".length)] = JSON.parse((await env.EQUIPES.get(k.name)) || "[]");
    return reponse(tout);
  }

  if (request.method === "PUT") {
    const compte = new URL(request.url).searchParams.get("compte") || "";
    if (!/^[\p{L}\p{N} _-]{1,30}$/u.test(compte)) return reponse("compte invalide", 400);
    const texte = await request.text();
    if (texte.length > MAX_OCTETS) return reponse("trop volumineux", 413);
    let equipes;
    try { equipes = JSON.parse(texte); } catch (e) { return reponse("JSON invalide", 400); }
    if (!valide(equipes)) return reponse("équipes invalides", 400);
    await env.EQUIPES.put("equipes:" + compte, JSON.stringify(equipes));
    // On attend la réponse de GitHub (moins d'une seconde) pour dire à la page si le recalcul est vraiment parti
    const relance = await relancer(env, compte).catch(e => ({ ok: false, raison: "GitHub injoignable" }));
    await env.EQUIPES.put("relance:derniere", JSON.stringify({ quand: new Date().toISOString(), compte, ...relance }));
    return reponse({ ok: true, compte, nombre: equipes.length, recalcul: relance.ok, raison: relance.raison || null });
  }

  return reponse("méthode non permise", 405);
}
