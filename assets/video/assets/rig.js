/* Character rigs for the onbelay hero film. Original vector drawings, no third-party art.
   A rig is a set of numbers (a pose); draw() turns the numbers into SVG transforms.
   GSAP tweens the numbers, so every frame depends on timeline time alone. */
(function () {
  var C = {
    navy: "#1d2733", navy2: "#2c3c53", navy3: "#3a4d68", chalk: "#f7f3ea", white: "#ffffff",
    amber: "#e6a100", amberL: "#f6b62b", amberD: "#b97f00", blue: "#1d5fc4", blueL: "#2f7fe0",
    blueD: "#174c9c", slate: "#6b7c8f", slateL: "#9fb0c3", skin: "#c98d5e", skinD: "#b0764b",
    hair: "#2a2130", blush: "#ef8f7a", red: "#e5484d", green: "#23875a"
  };
  var uid = 0;

  /* ---------- Crimp, the agent: a navy pebble under a helmet that is too big for it, amber mitts ---------- */
  var AGENT = { x: 0, y: 0, rot: 0, pivot: -110, sx: 1, sy: 1, aL: 12, aR: 12, lenL: 1, lenR: 1,
    legL: 0, legR: 0, px: 0, py: 0, lidU: 0, lidD: 0, lidTilt: 0, pup: 1, tilt: 0, lamp: 0,
    blush: 0, mouth: 0, sweat: 0, thumbL: 0, thumbR: 0, s: 1, blink: 0, breath: 0, wob: 0 };

  function agentMarkup() {
    var k = "ag" + (++uid);
    function eye(cx, n) {
      return '<g class="eye" transform="translate(' + cx + ',-112)">' +
        '<clipPath id="' + k + n + '"><ellipse rx="31" ry="35"/></clipPath>' +
        '<ellipse rx="31" ry="35" fill="' + C.white + '"/>' +
        '<g clip-path="url(#' + k + n + ')">' +
        '<g class="pupil"><circle r="15" fill="' + C.navy + '"/><circle cx="-5" cy="-6" r="5.5" fill="' + C.white + '"/></g>' +
        '<rect class="lidU" x="-40" y="-40" width="80" height="0" fill="' + C.navy + '"/>' +
        '<ellipse class="lidD" cx="0" cy="80" rx="46" ry="40" fill="' + C.navy2 + '"/>' +
        '</g></g>';
    }
    function arm(cls, tx) {
      return '<g class="' + cls + '"><line class="bone" x1="0" y1="0" x2="0" y2="52" stroke="' + C.navy2 +
        '" stroke-width="36" stroke-linecap="round"/><g class="mitt"><rect class="thumb" x="' + (tx - 11) + '" y="-50" width="22" height="40" rx="11" fill="' +
        C.amberL + '"/><rect class="palm" x="-25" y="-25" width="50" height="50" rx="25" fill="' + C.amberL + '"/>' +
        '<path class="open" d="M-12,8 Q0,16 12,8" fill="none" stroke="' + C.amberD + '" stroke-width="4" stroke-linecap="round"/>' +
        '<path class="fist" d="M-15,-5 h30 M-16,5 h32 M-14,15 h28" fill="none" stroke="' + C.amberD + '" stroke-width="4" stroke-linecap="round" opacity="0"/></g></g>';
    }
    function leg(cls, dx) {
      return '<g class="' + cls + '"><line x1="0" y1="0" x2="0" y2="26" stroke="' + C.navy2 +
        '" stroke-width="38" stroke-linecap="round"/><ellipse cx="' + dx + '" cy="38" rx="31" ry="17" fill="' + C.slate + '"/>' +
        '<ellipse cx="' + dx + '" cy="45" rx="31" ry="9" fill="' + C.slateL + '"/></g>';
    }
    return '<g class="ag">' +
      leg("legL", -6) + leg("legR", 6) +
      '<g class="torso">' +
      '<path d="M-100,-105 C-100,-175 -60,-210 0,-210 C60,-210 100,-175 100,-105 C100,-50 70,-18 0,-18 C-70,-18 -100,-50 -100,-105 Z" fill="' + C.navy + '"/>' +
      '<ellipse cx="0" cy="-74" rx="60" ry="42" fill="' + C.navy2 + '"/>' +
      '<path d="M-96,-60 Q0,-28 96,-60" fill="none" stroke="' + C.slateL + '" stroke-width="15" stroke-linecap="round"/>' +
      '<circle cx="0" cy="-44" r="11" fill="none" stroke="' + C.chalk + '" stroke-width="6"/>' +
      '<ellipse class="blush" cx="-66" cy="-84" rx="15" ry="9" fill="' + C.blush + '" opacity="0"/>' +
      '<ellipse class="blush" cx="66" cy="-84" rx="15" ry="9" fill="' + C.blush + '" opacity="0"/>' +
      '<path class="mouth" d="M-11,-79 Q0,-69 11,-79" fill="none" stroke="' + C.chalk + '" stroke-width="6" stroke-linecap="round" opacity="0"/>' +
      eye(-40, "l") + eye(40, "r") +
      '<g class="helmet">' +
      '<path d="M-110,-146 C-112,-250 112,-250 110,-146 Q0,-124 -110,-146 Z" fill="' + C.amber + '"/>' +
      '<path d="M-84,-176 C-78,-222 -30,-236 6,-236" fill="none" stroke="' + C.amberL + '" stroke-width="13" stroke-linecap="round"/>' +
      '<path d="M-110,-146 Q0,-124 110,-146" fill="none" stroke="' + C.amberD + '" stroke-width="9" stroke-linecap="round"/>' +
      '<rect x="-25" y="-197" width="50" height="40" rx="13" fill="' + C.navy2 + '"/>' +
      '<circle cx="0" cy="-177" r="13" fill="#cfc5a8"/><circle class="lampOn" cx="0" cy="-177" r="13" fill="#fff6cf" opacity="0"/>' +
      '</g>' +
      '<path class="sweat" d="M118,-196 q14,22 0,30 q-14,-8 0,-30 Z" fill="' + C.blueL + '" opacity="0"/>' +
      '</g>' +
      '<g class="armL" transform="translate(-90,-112)">' + arm("a", 12) + '</g>' +
      '<g class="armR" transform="translate(90,-112)">' + arm("a", -12) + '</g>' +
      '</g>';
  }

  function drawAgent(el, p) {
    var q = el.__q || (el.__q = {
      root: el.querySelector(".ag"), legL: el.querySelector(".legL"), legR: el.querySelector(".legR"),
      aL: el.querySelector(".armL .a"), aR: el.querySelector(".armR .a"), helmet: el.querySelector(".helmet"),
      pupils: el.querySelectorAll(".pupil"), lidU: el.querySelectorAll(".lidU"), lidD: el.querySelectorAll(".lidD"),
      lamp: el.querySelector(".lampOn"), blush: el.querySelectorAll(".blush"), mouth: el.querySelector(".mouth"),
      sweat: el.querySelector(".sweat"), torso: el.querySelector(".torso")
    });
    q.root.setAttribute("transform", "translate(" + p.x + "," + p.y + ") scale(" + p.s + ") translate(0," + p.pivot + ") rotate(" + p.rot +
      ") translate(0," + (-p.pivot) + ") scale(" + p.sx + "," + (p.sy * (1 + 0.018 * p.breath)) + ")");
    q.legL.setAttribute("transform", "translate(-46,-48) rotate(" + p.legL + ")");
    q.legR.setAttribute("transform", "translate(46,-48) rotate(" + (-p.legR) + ")");
    [[q.aL, p.aL, p.lenL, p.thumbL], [q.aR, -p.aR, p.lenR, p.thumbR]].forEach(function (a) {
      a[0].setAttribute("transform", "rotate(" + a[1] + ")");
      var L = 52 * a[2];
      a[0].querySelector(".bone").setAttribute("y2", L);
      /* the mitt is counter-rotated so a raised thumb always points up */
      var f = a[3];
      a[0].querySelector(".mitt").setAttribute("transform", "translate(0," + (L + 12) + ") rotate(" + (-a[1] - p.rot) + ") scale(" + (1 + 0.16 * f) + ")");
      a[0].querySelector(".thumb").setAttribute("transform", "scale(1," + (0.2 + 0.8 * f) + ")");
      a[0].querySelector(".palm").setAttribute("rx", 25 - 9 * f);
      a[0].querySelector(".open").setAttribute("opacity", 1 - f);
      a[0].querySelector(".fist").setAttribute("opacity", f);
    });
    for (var i = 0; i < 2; i++) {
      q.pupils[i].setAttribute("transform", "translate(" + p.px + "," + p.py + ") scale(" + p.pup + ")");
      var t = (i === 0 ? 1 : -1) * p.lidTilt;
      q.lidU[i].setAttribute("height", 76 * Math.max(p.lidU, p.blink) + 4);
      q.lidU[i].setAttribute("transform", "rotate(" + t + ")");
      q.lidD[i].setAttribute("cy", 80 - 72 * p.lidD);
      q.blush[i].setAttribute("opacity", p.blush);
    }
    q.helmet.setAttribute("transform", "rotate(" + p.tilt + " 0 -150)");
    q.lamp.setAttribute("opacity", p.lamp);
    q.mouth.setAttribute("opacity", p.mouth);
    q.mouth.setAttribute("d", p.wob > 0.5 ? "M-14,-75 q3.5,-7 7,0 q3.5,7 7,0 q3.5,-7 7,0 q3.5,6 7,0" : "M-11,-79 Q0,-69 11,-79");
    q.sweat.setAttribute("opacity", p.sweat);
  }

  /* ---------- the dev: blue hoodie, mug, patience ---------- */
  var DEV = { x: 0, y: 0, s: 1, lean: 0, bob: 0, aL: 8, aR: 8, lenL: 1, lenR: 1, legL: 0, legR: 0, head: 0,
    ex: 0, ey: 0, lid: 0, twitch: 0, brow: 0, mood: 0, mug: 0, steam: 0, face: 1, blink: 0 };

  function devMarkup() {
    function arm(cls, x, col) {
      return '<g class="' + cls + '" transform="translate(' + x + ',-372)"><g class="a"><line class="bone" x1="0" y1="0" x2="0" y2="128" stroke="' + col +
        '" stroke-width="48" stroke-linecap="round"/><g class="hand"><g class="mug" opacity="0"><path d="M18,-6 h20 a14,14 0 0 1 0,30 h-14" fill="none" stroke="' +
        C.chalk + '" stroke-width="9"/><rect x="-22" y="-26" width="46" height="52" rx="8" fill="' + C.chalk + '"/><rect x="-22" y="-26" width="46" height="12" rx="6" fill="#e3dccb"/>' +
        '<path class="steam" d="M-8,-40 q-10,-14 0,-28 q10,-14 0,-28 M12,-44 q-10,-12 0,-24 q10,-12 0,-24" fill="none" stroke="' + C.slateL + '" stroke-width="6" stroke-linecap="round" opacity="0.8"/></g>' +
        '<circle r="25" fill="' + C.skin + '"/></g></g></g>';
    }
    function leg(cls, x, dx) {
      return '<g class="' + cls + '" transform="translate(' + x + ',-200)"><g class="l"><line x1="0" y1="0" x2="0" y2="168" stroke="' + C.navy2 +
        '" stroke-width="58" stroke-linecap="round"/><ellipse cx="' + dx + '" cy="186" rx="44" ry="20" fill="' + C.chalk + '"/><rect x="' + (dx - 44) +
        '" y="186" width="88" height="14" rx="7" fill="' + C.slateL + '"/></g></g>';
    }
    return '<g class="dv">' + leg("legL", -36, -8) + leg("legR", 36, 8) +
      '<g class="upper">' +
      arm("armL", -80, C.blueD) +
      '<ellipse cx="0" cy="-400" rx="78" ry="36" fill="' + C.blueD + '"/>' +
      '<rect x="-92" y="-408" width="184" height="226" rx="62" fill="' + C.blue + '"/>' +
      '<path d="M-48,-262 h96 v34 a18,18 0 0 1 -18,18 h-60 a18,18 0 0 1 -18,-18 Z" fill="' + C.blueD + '"/>' +
      '<path d="M-10,-404 v44 M10,-404 v52" stroke="' + C.chalk + '" stroke-width="5" stroke-linecap="round"/>' +
      '<g class="head">' +
      '<circle cx="-62" cy="-470" r="14" fill="' + C.skinD + '"/><circle cx="62" cy="-470" r="14" fill="' + C.skinD + '"/>' +
      '<circle cx="0" cy="-474" r="66" fill="' + C.skin + '"/>' +
      '<path d="M-68,-486 C-76,-566 74,-570 68,-486 C52,-520 14,-528 -8,-520 C-30,-512 -52,-512 -68,-486 Z" fill="' + C.hair + '"/>' +
      '<path d="M6,-552 q22,-34 48,-16 q-22,2 -28,24 Z" fill="' + C.hair + '"/>' +
      '<g class="face">' +
      '<g class="eyes"><ellipse class="eL" cx="-25" cy="-470" rx="8" ry="11" fill="' + C.hair + '"/><ellipse class="eR" cx="25" cy="-470" rx="8" ry="11" fill="' + C.hair + '"/>' +
      '<circle cx="-27" cy="-474" r="3" fill="#fff"/><circle cx="23" cy="-474" r="3" fill="#fff"/></g>' +
      '<line class="bL" x1="-38" y1="-496" x2="-14" y2="-496" stroke="' + C.hair + '" stroke-width="6" stroke-linecap="round"/>' +
      '<line class="bR" x1="14" y1="-496" x2="38" y2="-496" stroke="' + C.hair + '" stroke-width="6" stroke-linecap="round"/>' +
      '<path class="mouth" d="" fill="none" stroke="' + C.hair + '" stroke-width="6" stroke-linecap="round"/>' +
      '</g></g>' +
      arm("armR", 80, C.blue) +
      '</g></g>';
  }

  function drawDev(el, p) {
    var q = el.__q || (el.__q = {
      root: el.querySelector(".dv"), upper: el.querySelector(".upper"), head: el.querySelector(".head"),
      aL: el.querySelector(".armL .a"), aR: el.querySelector(".armR .a"), legL: el.querySelector(".legL .l"), legR: el.querySelector(".legR .l"),
      eyes: el.querySelector(".eyes"), eL: el.querySelector(".eL"), eR: el.querySelector(".eR"), bL: el.querySelector(".bL"), bR: el.querySelector(".bR"),
      mouth: el.querySelector(".mouth"), mug: el.querySelector(".armR .mug"), steam: el.querySelector(".armR .steam"), face: el.querySelector(".face")
    });
    q.root.setAttribute("transform", "translate(" + p.x + "," + (p.y - p.bob) + ") scale(" + p.s + ")");
    q.upper.setAttribute("transform", "rotate(" + p.lean + " 0 -200)");
    q.head.setAttribute("transform", "rotate(" + p.head + " 0 -410)");
    q.legL.setAttribute("transform", "rotate(" + p.legL + ")");
    q.legR.setAttribute("transform", "rotate(" + (-p.legR) + ")");
    [[q.aL, p.aL, p.lenL], [q.aR, -p.aR, p.lenR]].forEach(function (a) {
      a[0].setAttribute("transform", "rotate(" + a[1] + ")");
      var L = 128 * a[2];
      a[0].querySelector(".bone").setAttribute("y2", L);
      a[0].querySelector(".hand").setAttribute("transform", "translate(0," + (L + 10) + ") rotate(" + (-a[1]) + ")");
    });
    q.eyes.setAttribute("transform", "translate(" + p.ex + "," + p.ey + ")");
    var lid = Math.max(p.lid, p.blink);
    q.eL.setAttribute("ry", 11 * (1 - 0.92 * lid));
    q.eR.setAttribute("ry", 11 * (1 - 0.92 * Math.max(lid, p.twitch)));
    q.bL.setAttribute("transform", "rotate(" + (-p.brow) + " -26 -496) translate(0," + (-Math.abs(p.brow) * 0.2) + ")");
    q.bR.setAttribute("transform", "rotate(" + p.brow + " 26 -496) translate(0," + (-Math.abs(p.brow) * 0.2 + 6 * p.twitch) + ")");
    q.mouth.setAttribute("d", "M-16,-442 Q0," + (-442 + 16 * p.mood) + " 16,-442");
    q.mug.setAttribute("opacity", p.mug);
    q.steam.setAttribute("opacity", 0.8 * p.steam);
    q.face.setAttribute("opacity", p.face);
  }

  /* ---------- pose engine ---------- */
  function makeRig(el, markup, defaults, draw, extra) {
    el.innerHTML = markup;
    var live = {}, key = {}, busy = {}, proxy = {}, k;
    for (k in defaults) { live[k] = defaults[k]; key[k] = defaults[k]; busy[k] = -1; }
    function redraw() { draw(el, live); if (extra) extra(live); }
    Object.keys(defaults).forEach(function (name) {
      Object.defineProperty(proxy, name, { get: function () { return live[name]; }, set: function (v) { live[name] = v; redraw(); } });
    });
    redraw();
    return {
      el: el, live: live, key: key,
      /* start pose, before the timeline is built */
      set: function (vals) { for (var n in vals) { live[n] = vals[n]; key[n] = vals[n]; } redraw(); return this; },
      /* tween to a pose: explicit from and to, so a seek to any frame lands the same */
      to: function (tl, at, dur, vals, ease) {
        var from = {}, to = { duration: dur, ease: ease || "power2.inOut", immediateRender: false };
        for (var n in vals) {
          if (!(n in key)) throw new Error("rig: unknown part " + n);
          if (at < busy[n] - 1e-6) window.OB.clashes.push(n + " @" + at);
          from[n] = key[n]; to[n] = vals[n]; key[n] = vals[n]; busy[n] = at + dur;
        }
        tl.fromTo(proxy, from, to, at);
        return this;
      }
    };
  }

  var POSE = {
    /* Crimp */
    idle: { aL: 14, aR: 14, lenL: 1, lenR: 1, legL: 0, legR: 0, rot: 0, sx: 1, sy: 1 },
    hang: { aL: 105, aR: 105, lenL: 1, lenR: 1, legL: 14, legR: 14, rot: 0, sx: 1, sy: 1 },
    reachUp: { aL: 100, aR: 168, lenL: 1, lenR: 1.35, legL: 22, legR: -4, rot: -5 },
    think: { aL: 100, aR: -38, lenL: 1, lenR: 0.62, tilt: -9, px: -7, py: -10, lidU: 0.2 },
    lunge: { aL: 55, aR: 96, lenL: 1.1, lenR: 1.8, legL: 38, legR: 42, rot: 20, sx: 1.22, sy: 0.86, px: 11, pup: 1.2 },
    dangle: { aL: 120, aR: 98, lenL: 1.1, lenR: 1.6, legL: 26, legR: 22, rot: 6, sx: 1, sy: 1, px: 12, py: -1 },
    sheepish: { aL: 150, aR: 95, lenL: 1.1, lenR: 1.45, thumbL: 1, px: -3, py: 3, lidU: 0.3, lidTilt: -16, blush: 1, mouth: 1, wob: 1, tilt: 4, sweat: 1 },
    cheer: { aL: 162, aR: 162, lenL: 1.2, lenR: 1.2, legL: 26, legR: 26, sx: 0.96, sy: 1.06, mouth: 1, lidD: 0.38 },
    /* the dev */
    dNeutral: { aL: 8, aR: 8, lenL: 1, lenR: 1, lean: 0, head: 0, lid: 0, brow: 0, mood: 0, twitch: 0 },
    dTwitch: { twitch: 1, brow: -9, mood: -0.35 },
    dSigh: { lean: 4, head: 7, lid: 0.55, mood: -0.7, brow: 4 },
    dSip: { aR: -139, lenR: 0.64, mug: 1, steam: 1, lid: 0.7, mood: 0.4, head: -3 },
    dSmile: { mood: 1, brow: 7, lid: 0 },
    dLookUp: { head: -8, ex: 6, ey: -5 }
  };
  /* a bag of numbers with the same explicit from-to tweening as a rig (camera, rope, clock hands) */
  function state(defaults, redraw) {
    var holder = document.createElementNS("http://www.w3.org/2000/svg", "g");
    return makeRig(holder, "", defaults, function (el, live) { redraw(live); });
  }
  window.OB = {
    C: C, POSE: POSE, clashes: [], state: state,
    agent: function (el, extra) { return makeRig(el, agentMarkup(), AGENT, drawAgent, extra); },
    dev: function (el, extra) { return makeRig(el, devMarkup(), DEV, drawDev, extra); },
    /* the rope: amber with blue flecks, as in the wordmark; a sagging curve when slack, a line when taut */
    ropePath: function (ax, ay, bx, by, sag) {
      var mx = (ax + bx) / 2 + sag * 0.35, my = (ay + by) / 2 + sag;
      return "M" + ax + "," + ay + " Q" + mx + "," + my + " " + bx + "," + by;
    }
  };
})();
