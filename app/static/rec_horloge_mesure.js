/* Story 2.3 (revue § B, ADR 0002) : horloge de la mesure de niveau du micro, dans un worker DÉDIÉ.
   Onglet caché, le setInterval de la PAGE tombe à 1 tick/s (alerte R5 vers 358 s au lieu de 90 s) ;
   celui d'un worker dédié garde sa cadence (mesure du 2026-12-02 : 239-240 ticks/min, écart max 284 ms).
   Portée de worker : ni DOM ni `window`. Fichier servi par l'application, admis par la source `'self'`
   de la CSP (`script-src 'self' 'unsafe-inline'`, sans `worker-src`) ; jamais un worker `blob:`.
   Protocole : la page envoie UN message, la période en ms (`recNiveau.TICK_MS` si le module est chargé,
   sinon 250 : rec_audio_source.js, periodeMesure()). Le worker poste alors un message (0) à chaque
   période jusqu'à terminate(). Un 2e message est ignoré ; une période illisible vaut 250. */
(function () {
  'use strict';
  var minuteur = null;
  self.onmessage = function (e) {
    if (minuteur !== null) return;
    var periode = Number(e && e.data);
    if (!(periode > 0) || !isFinite(periode)) periode = 250;
    minuteur = setInterval(function () { postMessage(0); }, periode);
  };
})();
