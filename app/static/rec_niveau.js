/* Décision « niveau plat » (Story 2.3, AC2.3.1) : MODULE PUR, aucun DOM.

   Le navigateur mesure le niveau du micro (rec_audio_source.js, crochet `niveau`) et
   ce module décide s'il est resté plat assez longtemps pour prévenir l'utilisateur,
   sans attendre le verdict du serveur (≈ 2 min au plus tôt).

   Règle R5 : fenêtre glissante de W = PLAT_ALERTE_S * 1000 / TICK_MS ticks ; la
   décision porte sur la PUISSANCE MOYENNE de la fenêtre pleine (une rafale brève ne
   remet pas la fenêtre à zéro). Hystérésis : plat sous NIVEAU_PLAT_DBFS, fin à partir
   de NIVEAU_FIN_DBFS. Un trou de mesure > TROU_MAX_MS remet tout à zéro : échec OUVERT,
   jamais d'alerte à cause d'un trou de mesure.

   Chargé SANS `defer` (cf. base.html). */
(function () {
  'use strict';

  var NIVEAU_PLAT_DBFS = -50;
  var NIVEAU_FIN_DBFS = -47;
  var PLAT_ALERTE_S = 90;
  var TICK_MS = 250;
  var TROU_MAX_MS = 5000;
  var W = PLAT_ALERTE_S * 1000 / TICK_MS;   // 360 ticks

  function creer() {
    var puissances, instants, i, recus, somme, plat, debutPlatMs, dernierTMs, minutes;

    function reset() {
      puissances = new Float64Array(W);
      instants = new Float64Array(W);
      i = 0; recus = 0; somme = 0;
      plat = false; debutPlatMs = 0; dernierTMs = null; minutes = 0;
    }
    reset();

    function niveau(dbfs, tMs) {
      var valide = typeof dbfs === 'number' && (isFinite(dbfs) || dbfs === -Infinity) &&
                   typeof tMs === 'number' && isFinite(tMs) &&
                   (dernierTMs === null || tMs > dernierTMs);
      if (!valide) return { plat: plat, change: false, minutes: minutes };
      var avant = plat;
      if (dernierTMs !== null && tMs - dernierTMs > TROU_MAX_MS) reset();
      var e = Math.pow(10, dbfs / 10);
      somme += e - puissances[i];
      puissances[i] = e;
      instants[i] = tMs;
      i = (i + 1) % W;
      recus++;
      dernierTMs = tMs;
      if (recus >= W) {
        var db = 10 * Math.log10(Math.max(somme / W, 1e-12));
        if (!plat && db < NIVEAU_PLAT_DBFS) {
          plat = true;
          debutPlatMs = instants[i];          // le plus ancien tick de la fenêtre
        } else if (plat && db >= NIVEAU_FIN_DBFS) {
          plat = false;
        }
      }
      minutes = plat ? Math.max(1, Math.floor((tMs - debutPlatMs) / 60000)) : 0;
      return { plat: plat, change: plat !== avant, minutes: minutes };
    }

    return {
      niveau: niveau,
      etat: function () { return { plat: plat, minutes: minutes }; },
      reset: reset
    };
  }

  var API = {
    NIVEAU_PLAT_DBFS: NIVEAU_PLAT_DBFS,
    NIVEAU_FIN_DBFS: NIVEAU_FIN_DBFS,
    PLAT_ALERTE_S: PLAT_ALERTE_S,
    TICK_MS: TICK_MS,
    TROU_MAX_MS: TROU_MAX_MS,
    creer: creer
  };
  if (typeof window !== 'undefined') window.recNiveau = API;
  if (typeof module !== 'undefined' && module.exports) module.exports = API;
})();
