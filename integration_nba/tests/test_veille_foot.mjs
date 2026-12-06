// Robot de veille : les veilles foot relancent le dépôt foot avec son jeton, sans toucher aux clés NBA.
import assert from "node:assert/strict";
import { veiller, FLUX_FOOT } from "../worker/logique.js";

const kv = new Map();
const env = { GITHUB_JETON_FOOT: "x", EQUIPES: {
  get: async k => kv.get(k) ?? null, put: async (k, v) => { kv.set(k, v); } } };
const appels = [];
globalThis.fetch = async (url, o) => { appels.push({ url, corps: JSON.parse(o.body), jeton: o.headers.Authorization }); return { status: 204 }; };

const t = Date.parse("2026-12-08T19:15:00Z");
kv.set("foot:veilles", JSON.stringify({ veilles: { William: ["2026-12-08T19:15:00Z"] } }));
kv.set("veilles", JSON.stringify({ veilles: { William: ["2026-12-08T19:15:00Z"] } }));

assert.deepEqual(await veiller(env, t - 20 * 60000, FLUX_FOOT), { relance: null, raison: "rien à l'heure" });
assert.deepEqual(await veiller(env, t - 5 * 60000, FLUX_FOOT), { relance: ["William"], ok: true });
assert.equal(appels.length, 1);
assert.match(appels[0].url, /sorare-set-foot\/actions\/workflows\/passage\.yml/);
assert.equal(appels[0].jeton, "Bearer x");
assert.deepEqual(appels[0].corps.inputs, { compte: "William" });
assert.ok(kv.get("foot:fait:William:2026-12-08T19:15:00Z"));
assert.ok(!kv.has("fait:William:2026-12-08T19:15:00Z"));          // clés NBA intactes
assert.deepEqual(await veiller(env, t - 4 * 60000, FLUX_FOOT), { relance: null, raison: "rien à l'heure" });  // une seule fois
assert.deepEqual(await veiller(env, t), { relance: null, raison: "non configuré" });   // flux NBA : son jeton manque ici
console.log("veille foot : ok");
