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

const AVANCE_MIN = 6;        // relance 6 min avant l'heure de veille
const RETARD_MAX_MIN = 15;   // une veille manquée de plus de 15 min est abandonnée (le match approche)
const REGROUPER_MIN = 10;    // une veille qui tombe dans les 10 min suivantes part avec celle-ci

async function relancer(env, compte) {
  const r = await fetch("https://api.github.com/repos/Bostonceltic357/sorare-set-nba/actions/workflows/passage.yml/dispatches", {
    method: "POST",
    headers: { Authorization: "Bearer " + env.GITHUB_JETON, Accept: "application/vnd.github+json",
               "User-Agent": "set-nba-veille", "X-GitHub-Api-Version": "2022-11-28", "content-type": "application/json" },
    body: JSON.stringify({ ref: "main", inputs: { compte } }),
  });
  return r.status;
}

export async function veiller(env, maintenant = Date.now()) {
  if (!env.EQUIPES || !env.GITHUB_JETON) return { relance: null, raison: "non configuré" };
  const v = JSON.parse((await env.EQUIPES.get("veilles")) || "{}").veilles || {};
  const dues = [];
  for (const [compte, heures] of Object.entries(v)) {
    for (const a of heures) {
      const t = Date.parse(a), depart = t - AVANCE_MIN * 60000;
      if (maintenant < depart - REGROUPER_MIN * 60000 || maintenant > t + RETARD_MAX_MIN * 60000) continue;
      const cle = "fait:" + compte + ":" + a;
      if (await env.EQUIPES.get(cle)) continue;
      dues.push({ compte, cle, depart });
    }
  }
  // Rien n'est encore à son heure de départ : on attend (les veilles proches partiront avec la première)
  if (!dues.some(d => d.depart <= maintenant)) return { relance: null, raison: "rien à l'heure" };
  const comptes = [...new Set(dues.map(d => d.compte))];
  const statut = await relancer(env, comptes.length === 1 ? comptes[0] : "");
  const ok = statut === 204;
  if (ok) for (const d of dues) await env.EQUIPES.put(d.cle, "1", { expirationTtl: 172800 });
  // Trace du dernier essai, affichée dans le journal de chaque passage (publier.sh)
  await env.EQUIPES.put("veille:derniere", JSON.stringify({ quand: new Date(maintenant).toISOString(), comptes, statut }));
  return { relance: comptes, ok };
}
