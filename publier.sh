#!/usr/bin/env bash
# Publication sur Cloudflare Pages : page chiffrée + service d'enregistrement des équipes (functions/ et KV).
# Variables : PAGE_MOT_DE_PASSE, CLOUDFLARE_API_TOKEN, CLOUDFLARE_ACCOUNT_ID, PROJET.
# Si le jeton n'a pas le droit « Workers KV Storage », la page est publiée sans le service : rien ne casse.
set -euo pipefail
WR="npx --yes wrangler@4"

# Cloudflare répond parfois 503 quelques instants (13 novembre 2026) : chaque appel est retenté jusqu'à 3 fois.
essayer() {
  local i
  for i in 1 2 3; do
    "$@" && return 0
    echo "Cloudflare indisponible, nouvel essai dans $((i * 20)) s…"
    sleep $((i * 20))
  done
  return 1
}
# Secret de la page : retenté, et non bloquant (un secret déjà posé reste en place d'une publication à l'autre)
secret_page() {
  local i
  for i in 1 2 3; do
    printf '%s' "$2" | $WR pages secret put "$1" --project-name "$PROJET" >/dev/null && return 0
    sleep $((i * 20))
  done
  echo "::warning::Secret $1 non mis à jour (Cloudflare indisponible) : l'ancien reste en place."
}

python chiffrer.py site publie
test ! -e publie/donnees.json

$WR pages project create "$PROJET" --production-branch main >/dev/null 2>&1 || true

# Espace de stockage des équipes : retrouvé par son nom, créé s'il n'existe pas
trouver_id() {
  $WR kv namespace list 2>/dev/null | python -c "import json, sys
t = sys.stdin.read()
try:
    l = json.loads(t[t.find('['):]) if '[' in t else []
except ValueError:
    l = []
print(next((n['id'] for n in l if n.get('title') == 'set-nba-equipes'), ''))" || true
}
ID=""
for essai in 1 2 3; do
  ID=$(trouver_id)
  [ -n "$ID" ] && break
  sleep $((essai * 20))
done
if [ -z "$ID" ]; then
  $WR kv namespace create set-nba-equipes >/dev/null 2>&1 || true
  ID=$(trouver_id)
fi

{
  echo "name = \"$PROJET\""
  echo 'pages_build_output_dir = "publie"'
  echo 'compatibility_date = "2026-11-01"'
  if [ -n "$ID" ]; then
    echo '[[kv_namespaces]]'
    echo 'binding = "EQUIPES"'
    echo "id = \"$ID\""
  fi
} > wrangler.toml

# Jeton GitHub (recalcul après enregistrement et veille de dernière minute) : dit clairement s'il manque
if [ -z "${JETON_RELANCE:-}" ]; then
  echo "::warning::Secret JETON_RELANCE absent du dépôt : ni recalcul après enregistrement, ni veille de dernière minute."
fi
if [ -n "$ID" ]; then
  # Derniers essais de relance (page et robot de veille), pour voir s'ils aboutissent
  for cle in relance:derniere veille:derniere; do
    echo "Dernier essai $cle : $($WR kv key get "$cle" --namespace-id "$ID" --remote 2>/dev/null || echo 'aucun')"
  done
  # Le service ne connaît que l'empreinte du jeton tiré du mot de passe
  secret_page ECRITURE_EMPREINTE "$(python equipes.py --empreinte)"
  echo "Service des équipes : stockage $ID, prêt."
  if [ -n "${JETON_RELANCE:-}" ]; then
    secret_page GITHUB_JETON "$JETON_RELANCE"
    echo "Recalcul après enregistrement : activé."
  fi
else
  echo "::warning::Stockage KV indisponible (droit « Workers KV Storage : Edit » manquant sur le jeton ?) : page publiée sans la saisie des équipes."
fi

essayer $WR pages deploy --branch main --commit-dirty=true

# Robot de veille (worker/veille.js) : relance le calcul d'un compte 30 min avant le premier match de chaque équipe.
# Il lit les heures de veille du passage dans le même stockage KV. Sans le droit « Workers Scripts : Edit » sur le
# jeton, il n'est pas installé : la page reste publiée, seules les veilles manquent.
if [ -n "$ID" ] && [ -f donnees/veilles.json ]; then
  $WR kv key put veilles --namespace-id "$ID" --path donnees/veilles.json --remote >/dev/null \
    || echo "::warning::Heures de veille non publiées."
  if [ -n "${JETON_RELANCE:-}" ]; then
    {
      echo 'name = "set-nba-veille"'
      echo 'main = "veille.js"'
      echo 'compatibility_date = "2026-11-01"'
      echo '[[kv_namespaces]]'
      echo 'binding = "EQUIPES"'
      echo "id = \"$ID\""
      echo '[triggers]'
      echo 'crons = ["*/5 * * * *"]'
    } > worker/wrangler.toml
    if sortie_worker=$($WR deploy --config worker/wrangler.toml 2>&1); then
      printf '%s' "$JETON_RELANCE" | $WR secret put GITHUB_JETON --config worker/wrangler.toml >/dev/null 2>&1 \
        && echo "Robot de veille : actif." || echo "::warning::Robot de veille installé sans son jeton GitHub."
    else
      echo "::warning::Robot de veille non installé. Réponse de Cloudflare : $(echo "$sortie_worker" | grep -iE "error|erreur|authentication|permission|code" | head -3 | tr '
' ' ')"
    fi
  fi
fi
