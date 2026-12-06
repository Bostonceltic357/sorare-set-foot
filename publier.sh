#!/usr/bin/env bash
# Échanges avec Cloudflare. Le foot n'a pas de page à lui : il s'affiche dans l'onglet Foot de l'appli NBA et
# partage son stockage KV (espace « set-nba-equipes ») :
#   foot:etats    état du plateau et équipes posées de chaque compte, saisis dans la page (lu avant le passage)
#   foot:donnees  conseils du passage, chiffrés par le mot de passe de la page (écrit après le passage)
#   foot:veilles  heures de relance de dernière minute, pour le robot de veille NBA (écrit après le passage)
# Usage : bash publier.sh lire | bash publier.sh ecrire
# Variables : CLOUDFLARE_API_TOKEN, CLOUDFLARE_ACCOUNT_ID ; pour ecrire, PAGE_MOT_DE_PASSE.
set -euo pipefail
WR="npx --yes wrangler@4"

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
  echo "::warning::Stockage KV de l'appli NBA introuvable (jeton Cloudflare sans « Workers KV Storage : Edit » ?)."
  exit 1
fi

case "${1:-}" in
  lire)
    if $WR kv key get foot:etats --namespace-id "$ID" --remote > etats_page.json 2>/dev/null \
       && python -c "import json; json.load(open('etats_page.json', encoding='utf-8'))" 2>/dev/null; then
      echo "États saisis dans la page : lus."
    else
      echo "{}" > etats_page.json
      echo "Aucun état saisi dans la page : état par défaut de config.yaml."
    fi
    ;;
  ecrire)
    python - <<'PY'
import json, os
from chiffrer import chiffrer
mdp = os.environ.get("PAGE_MOT_DE_PASSE", "")
if not mdp:
    raise SystemExit("PAGE_MOT_DE_PASSE manquant : publication refusée (jamais de données en clair).")
with open("site/donnees.json", "rb") as f:
    paquet = chiffrer(f.read(), mdp)
os.makedirs("publie", exist_ok=True)
with open("publie/foot.chiffre.json", "w", encoding="utf-8") as f:
    json.dump(paquet, f)
PY
    $WR kv key put foot:donnees --namespace-id "$ID" --path publie/foot.chiffre.json --remote >/dev/null
    $WR kv key put foot:veilles --namespace-id "$ID" --path donnees/veilles.json --remote >/dev/null
    echo "Conseils foot chiffrés et publiés dans l'appli NBA ; heures de veille publiées."
    ;;
  *)
    echo "Usage : bash publier.sh lire|ecrire" >&2
    exit 2
    ;;
esac
