// Robot de veille (Cloudflare Worker) : point d'entrée du déclencheur toutes les 5 min. Logique : logique.js.
import { veiller } from "./logique.js";

export default {
  async scheduled(evenement, env, ctx) {
    ctx.waitUntil(veiller(env, evenement.scheduledTime));
  },
};
