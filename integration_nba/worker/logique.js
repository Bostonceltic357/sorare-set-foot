// Robot de veille (Cloudflare Worker, déclencheur toutes les 5 min).
//
// Le passage publie dans KV (clé « veilles ») l'heure de veille de chaque équipe qui peut encore changer :
// 30 min avant son premier match, heure où elle se fige. Le robot relance le calcul du compte quelques minutes
// avant cette heure (le calcul d'un compte prend ~4 min), pour que les absences de dernière minute soient vues
// et la page à jour au moment de la veille.
//
// Plusieurs comptes à relancer en même temps : un seul calcul de tous les comptes (GitHub ne garde qu'un
// passage en attente). Chaque veille n'est relancée qu'une fois (clé « fait:<compte>:<heure> », 2 jours).
// Secret GITHUB_JETON : jeton limité au dépôt, droit « Actions : écriture » seulement.
//
// Foot (onglet Foot) : même mécanisme pour le dépôt sorare-set-foot, avec ses propres clés (« foot:veilles »,
// « foot:fait:… ») et son propre jeton (GITHUB_JETON_FOOT). Ses heures de veille tombent environ 45 min avant le
// premier match de l'équipe conseillée, une fois les compos officielles publiées.

const AVANCE_MIN = 6;        // relance 6 min avant l'heure de veille
const RETARD_MAX_MIN = 15;   // une veille manquée de plus de 15 min est abandonnée (le match approche)
const REGROUPER_MIN = 10;    // une veille qui tombe dans les 10 min suivantes part avec celle-ci

export const FLUX_NBA = { depot: "Bostonceltic357/sorare-set-nba", jeton: "GITHUB_JETON", cle: "veilles", fait: "fait:",
                          trace: "veille:derniere", agent: "set-nba-veille" };
export const FLUX_FOOT = { depot: "Bostonceltic357/sorare-set-foot", jeton: "GITHUB_JETON_FOOT", cle: "foot:veilles",
                           fait: "foot:fait:", trace: "foot:veille:derniere", agent: "set-foot-veille" };

async function relancer(env, compte, flux) {
  const r = await fetch("https://api.github.com/repos/" + flux.depot + "/actions/workflows/passage.yml/dispatches", {
    method: "POST",
    headers: { Authorization: "Bearer " + env[flux.jeton], Accept: "application/vnd.github+json",
               "User-Agent": flux.agent, "X-GitHub-Api-Version": "2022-11-28", "content-type": "application/json" },
    body: JSON.stringify({ ref: "main", inputs: { compte } }),
  });
  return r.status;
}

export async function veiller(env, maintenant = Date.now(), flux = FLUX_NBA) {
  if (!env.EQUIPES || !env[flux.jeton]) return { relance: null, raison: "non configuré" };
  const v = JSON.parse((await env.EQUIPES.get(flux.cle)) || "{}").veilles || {};
  const dues = [];
  for (const [compte, heures] of Object.entries(v)) {
    for (const a of heures) {
      const t = Date.parse(a), depart = t - AVANCE_MIN * 60000;
      if (maintenant < depart - REGROUPER_MIN * 60000 || maintenant > t + RETARD_MAX_MIN * 60000) continue;
      const cle = flux.fait + compte + ":" + a;
      if (await env.EQUIPES.get(cle)) continue;
      dues.push({ compte, cle, depart });
    }
  }
  // Rien n'est encore à son heure de départ : on attend (les veilles proches partiront avec la première)
  if (!dues.some(d => d.depart <= maintenant)) return { relance: null, raison: "rien à l'heure" };
  const comptes = [...new Set(dues.map(d => d.compte))];
  const statut = await relancer(env, comptes.length === 1 ? comptes[0] : "", flux);
  const ok = statut === 204;
  if (ok) for (const d of dues) await env.EQUIPES.put(d.cle, "1", { expirationTtl: 172800 });
  // Trace du dernier essai, affichée dans le journal de chaque passage (publier.sh)
  await env.EQUIPES.put(flux.trace, JSON.stringify({ quand: new Date(maintenant).toISOString(), comptes, statut }));
  return { relance: comptes, ok };
}
