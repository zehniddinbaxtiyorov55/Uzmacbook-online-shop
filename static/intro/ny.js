/* MagicPro — Yangi yil kirish animatsiyasi (qor globusi + Qorbobo chanasi).
   intro.js bilan bir xil interfeys: window.MPIntro = {loadFonts, create, T_END, SHORT_START, WHITE}.
   Har bir kadr seek(t) ichida faqat vaqtdan hisoblanadi (kadrlar orasida holat saqlanmaydi).
   Sahna 300x566 dizayn birligida chiziladi, 390x844 mantiqiy maydonga 1.3 marta kattalashtiriladi. */
(function () {
  const T_END = 6.6, SW = 390, SH = 844, K = 1.3, DY = (SH - 566 * K) / 2 / K;
  const DEEP = "#14295C", BLUE = "#1F3F99", GOLD = "#E2B04A", INK = "#0B0B0D", SUB = "#7C7C84";
  const F = {unb: "700 12.5px MPUnb, Unbounded, sans-serif", pac: "19px MPPac, Pacifico, cursive",
             pro: "MPInt, Inter, sans-serif", tag: "800 17px MPInt, Inter, sans-serif", sub: "600 10.5px MPInt, Inter, sans-serif"};
  const FONTS = [["MPPac", "pacifico.woff2", {}], ["MPUnb", "unbounded.woff2", {weight: "700"}],
                 ["MPInt", "inter-800.woff2", {weight: "800"}], ["MPInt", "inter-600.woff2", {weight: "600"}]];
  function loadFonts(base) {
    return Promise.all(FONTS.map(([fam, file, d]) =>
      new FontFace(fam, "url(" + base + file + ")", d).load().then(f => document.fonts.add(f))));
  }
  const cl = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
  const P = (t, a, b) => cl((t - a) / (b - a));
  const eo = u => 1 - (1 - u) ** 3, eio = u => u < .5 ? 4 * u * u * u : 1 - (-2 * u + 2) ** 3 / 2;
  const R = i => { const s = Math.sin(i * 127.1 + 311.7) * 43758.5453; return s - Math.floor(s); };
  const LAY = [{n: 46, r: [.7, 1.3], sp: 16, col: "#d3ddef", sw: 6},
               {n: 30, r: [1.5, 2.3], sp: 30, col: "#b3c4e4", sw: 10},
               {n: 10, r: [3.6, 5], sp: 52, col: "#93abd8", sw: 16, star: 1}];
  const CX = 150, CY = 300, R0 = 112, MOON = [214, 92];

  function create(cv) {
    const x = cv.getContext("2d");
    let dpr = 1, s = 1, ox = 0, oy = 0, vw = 0, vh = 0, box = {x0: 0, x1: 300, y0: 0, y1: 566};
    function rr(a, b, w, h, r) {
      r = Math.max(0, Math.min(r, w / 2, h / 2));
      x.beginPath(); x.moveTo(a + r, b); x.arcTo(a + w, b, a + w, b + h, r); x.arcTo(a + w, b + h, a, b + h, r);
      x.arcTo(a, b + h, a, b, r); x.arcTo(a, b, a + w, b, r); x.closePath();
    }
    function resize() {
      dpr = Math.min(window.devicePixelRatio || 1, 2.5); vw = cv.clientWidth || innerWidth; vh = cv.clientHeight || innerHeight;
      cv.width = Math.round(vw * dpr); cv.height = Math.round(vh * dpr);
      s = Math.min(vw / SW, vh / 700); ox = (vw - SW * s) / 2; oy = (vh - SH * s) / 2;
      // ekranning ko'rinadigan qismi dizayn birligida (qor butun ekranga yog'ishi uchun)
      box = {x0: (-ox / s) / K, x1: ((vw - ox) / s) / K, y0: (-oy / s) / K - DY, y1: ((vh - oy) / s) / K - DY};
    }
    function flake(X, Y, r, a) {
      x.save(); x.translate(X, Y); x.rotate(a); x.lineWidth = 1.1; x.beginPath();
      for (let k = 0; k < 6; k++) {
        x.moveTo(0, 0); x.lineTo(r, 0); x.moveTo(r * .55, 0); x.lineTo(r * .8, r * .22);
        x.moveTo(r * .55, 0); x.lineTo(r * .8, -r * .22); x.rotate(Math.PI / 3);
      }
      x.stroke(); x.restore();
    }
    function snow(t, dens) {
      const w = box.x1 - box.x0, h = box.y1 - box.y0;
      LAY.forEach((L, li) => {
        x.fillStyle = L.col; x.strokeStyle = L.col;
        for (let i = 0; i < L.n * dens; i++) {
          const id = i + li * 100, r = L.r[0] + R(id) * (L.r[1] - L.r[0]), sp = L.sp * (.8 + R(id + 7) * .4);
          const Y = box.y0 + ((t * sp + R(id + 3) * h) % (h + 30)) - 15;
          const X = box.x0 + ((R(id + 5) * w + t * 6 * (li + 1) + Math.sin(t * .9 + id) * L.sw) % w + w) % w;
          if (Math.hypot(X - CX, Y - CY) < R0 + 4) continue;           // globus ichiga tashqi qor tushmaydi
          if (L.star) flake(X, Y, r, t * .6 + id); else { x.beginPath(); x.arc(X, Y, r, 0, 7); x.fill(); }
        }
      });
    }
    function logo(cx, top, w, lit) {
      if (lit <= 0) return;
      x.save(); x.globalAlpha = lit;
      x.font = F.unb; x.fillStyle = DEEP; x.textBaseline = "alphabetic";
      const a = x.measureText("uzmacb").width, kw = x.measureText("k").width, tw = 17, gap = 1.5;
      const total = a + gap + tw + gap + kw, lx = cx - total / 2, ly = top + 30;
      x.fillText("uzmacb", lx, ly);
      const px = lx + a + gap, py = ly - 9.2;
      x.strokeStyle = DEEP; x.lineWidth = 1.6; rr(px, py, tw, 9, 4.5); x.stroke();
      const k = eo(P(lit, .35, 1));
      x.fillStyle = BLUE; x.beginPath(); x.arc(px + 4.5 + (tw - 9) * k, py + 4.5, 3.1, 0, 7); x.fill();
      x.fillStyle = DEEP; x.fillText("k", px + tw + gap, ly);
      x.font = F.pac; const mw = x.measureText("magıc").width;
      const mx = cx - (mw + 24) / 2; x.fillText("magıc", mx, ly + 24);
      const pk = eo(P(lit, .5, 1));
      if (pk > 0) {
        x.save(); x.translate(mx + mw + 14, ly + 15); x.scale(pk, pk);
        x.fillStyle = DEEP; rr(-10, -5.5, 20, 11, 3.5); x.fill();
        x.fillStyle = "#fff"; x.font = "800 5.8px " + F.pro; x.textAlign = "center"; x.textBaseline = "middle"; x.fillText("PRO", 0, .4);
        x.restore();
      }
      x.restore();
    }
    function mac(by, open, lit, cap) {
      const cx = CX, bw = 150;
      x.fillStyle = "rgba(20,41,92,.08)"; x.beginPath(); x.ellipse(cx, by + 12, bw * .55, 5, 0, 0, 7); x.fill();
      const lh = 92 * open;
      if (lh > 1) {
        x.fillStyle = "#1C1C1F"; rr(cx - bw / 2 + 10, by - lh, bw - 20, lh, 8); x.fill();
        if (lh > 12) {
          x.fillStyle = lit > 0 ? `rgb(${Math.round(14 + 241 * lit)},${Math.round(14 + 241 * lit)},${Math.round(16 + 239 * lit)})` : "#0E0E10";
          rr(cx - bw / 2 + 15, by - lh + 5, bw - 30, lh - 9, 4); x.fill();
          x.fillStyle = "#2b2b30"; x.beginPath(); x.arc(cx, by - lh + 2.6, 1.2, 0, 7); x.fill();
        }
        if (open > .95) logo(cx, by - lh + 6, bw - 30, lit);
        if (cap > 0) {
          x.fillStyle = "#fff"; x.strokeStyle = "#DCE6F5"; x.lineWidth = 1; x.beginPath();
          const w = (bw - 20) * cap, l = cx - w / 2;
          x.moveTo(l, by - lh + 1); x.quadraticCurveTo(l + w * .25, by - lh - 5 * cap, cx, by - lh - 3.5 * cap);
          x.quadraticCurveTo(l + w * .75, by - lh - 6 * cap, l + w, by - lh + 1); x.closePath(); x.fill(); x.stroke();
        }
      }
      x.fillStyle = "#2A2A2E"; rr(cx - bw / 2, by, bw, 8, 3); x.fill();
      x.fillStyle = "#46464c"; rr(cx - 20, by, 40, 3, 1.5); x.fill();
    }
    function deer(X, Y, ph, col) {
      x.save(); x.translate(X, Y); x.fillStyle = col; x.strokeStyle = col; x.lineWidth = 1.6;
      x.beginPath(); x.ellipse(0, 0, 10, 4.5, 0, 0, 7); x.fill();
      x.beginPath(); x.moveTo(8, -2); x.lineTo(12, -9); x.stroke();
      x.beginPath(); x.ellipse(13.5, -10, 3.2, 2.2, .3, 0, 7); x.fill();
      x.lineWidth = 1; x.beginPath(); x.moveTo(12, -12); x.lineTo(10, -17); x.lineTo(8, -18); x.moveTo(11, -15); x.lineTo(13, -18); x.stroke();
      x.lineWidth = 1.4; const a = Math.sin(ph) * 4;
      x.beginPath(); x.moveTo(-6, 2); x.lineTo(-8 - a, 9); x.moveTo(-3, 2); x.lineTo(-3 + a, 9);
      x.moveTo(5, 2); x.lineTo(7 + a, 9); x.moveTo(7, 2); x.lineTo(6 - a, 9); x.stroke();
      x.restore();
    }
    function sleigh(t) {
      const ph = t * 14, BACK = "#3A5290";
      // 3 juft = 6 ta bug'u: orqa qatori ochroq rangda, biroz tepada
      for (let p = 2; p >= 0; p--) deer(24 + p * 25 + 4, -6 - p * 2.2, ph + p * 1.3 + .6, BACK);
      x.strokeStyle = DEEP; x.lineWidth = .8; x.beginPath(); x.moveTo(-8, -2);
      for (let p = 0; p < 3; p++) x.lineTo(24 + p * 25 - 8, -3 - p * 2.2);
      x.stroke();
      for (let p = 2; p >= 0; p--) deer(24 + p * 25, -2 - p * 2.2, ph + p * 1.3, DEEP);
      x.fillStyle = DEEP; x.beginPath();
      x.moveTo(-40, -4); x.lineTo(-14, -4); x.quadraticCurveTo(-8, -14, -12, -16); x.lineTo(-16, -6); x.lineTo(-36, -6);
      x.quadraticCurveTo(-42, -12, -40, -18); x.closePath(); x.fill();
      x.lineWidth = 1.4; x.beginPath(); x.moveTo(-44, 1); x.lineTo(-10, 1); x.quadraticCurveTo(-5, 1, -6, -3); x.stroke();
      x.fillStyle = "#c23a34"; x.beginPath(); x.arc(-28, -12, 4.5, 0, 7); x.fill();
      x.fillStyle = "#fff"; x.beginPath(); x.arc(-28, -17, 2, 0, 7); x.fill();
      x.fillStyle = GOLD; x.beginPath(); x.arc(-20, -13, 2.4, 0, 7); x.fill();       // sovg'a qopchasi
    }
    const S0 = 2.6, S1 = 5.6;                                                    // chana uchadigan vaqt
    const pathAt = u => { const a = Math.PI * (1 - u); return [CX + Math.cos(a) * 185, CY - R0 - 40 - Math.sin(a) * 72]; };
    const SP = Array.from({length: 40}, (_, i) => ({u: .06 + i * .023, dx: (R(i + 300) * 2 - 1) * 14}));

    function seek(t) {
      x.setTransform(dpr, 0, 0, dpr, 0, 0);
      x.fillStyle = "#FFFFFF"; x.fillRect(0, 0, vw, vh);
      x.setTransform(dpr * s * K, 0, 0, dpr * s * K, dpr * ox, dpr * (oy + DY * K * s));
      // oy
      x.fillStyle = "#EEF2FA"; x.beginPath(); x.arc(MOON[0], MOON[1], 34, 0, 7); x.fill();
      x.fillStyle = "#E4EAF6"; [[203, 84, 6], [224, 104, 4.5], [212, 98, 2.5]].forEach(([a, b, r]) => { x.beginPath(); x.arc(a, b, r, 0, 7); x.fill(); });
      snow(t, .6);
      // chana ortidan tushadigan tilla uchqunlar
      const su = P(t, S0, S1);
      SP.forEach((p, i) => {
        if (su < p.u) return;
        const age = (su - p.u) * (S1 - S0), [px, py] = pathAt(p.u);
        const X = px - 50 + p.dx + Math.sin(age * 3 + i) * 4, Y = py + 8 + age * 38;
        const life = 1 - P(age, 1.6, 2.6); if (life <= 0) return;
        const glass = Math.hypot(X - CX, Y - CY) < R0 + 2;
        x.globalAlpha = life * (glass ? .9 : 1); x.fillStyle = i % 3 ? GOLD : "#FFF2C9";
        x.beginPath(); x.arc(X, Y, glass ? 1.3 : 1.7 + (i % 4 === 0 ? .8 : 0), 0, 7); x.fill();
        if (i % 5 === 0 && !glass) { x.globalAlpha = life * .3; x.beginPath(); x.arc(X, Y, 4, 0, 7); x.fill(); }
      });
      x.globalAlpha = 1;
      // globus (boshida silkinadi)
      const sh = t < 1.1 ? Math.sin(t * 24) * .055 * (1 - t / 1.1) : 0;
      x.save(); x.translate(CX, CY + R0 + 40); x.rotate(sh); x.translate(-CX, -(CY + R0 + 40));
      x.fillStyle = "rgba(20,41,92,.10)"; x.beginPath(); x.ellipse(CX, CY + R0 + 52, 104, 8, 0, 0, 7); x.fill();
      x.fillStyle = DEEP; rr(CX - 80, CY + R0 - 6, 160, 48, 12); x.fill();
      x.fillStyle = BLUE; rr(CX - 90, CY + R0 - 14, 180, 14, 6); x.fill();
      x.strokeStyle = GOLD; x.lineWidth = 1; x.globalAlpha = .6; x.beginPath();
      x.moveTo(CX - 70, CY + R0 + 8); x.lineTo(CX + 70, CY + R0 + 8); x.moveTo(CX - 70, CY + R0 + 34); x.lineTo(CX + 70, CY + R0 + 34); x.stroke();
      x.globalAlpha = 1; x.fillStyle = GOLD; x.font = F.pac.replace("19px", "16px"); x.textAlign = "center"; x.fillText("magıc", CX, CY + R0 + 27);
      x.textAlign = "left";
      x.save(); x.beginPath(); x.arc(CX, CY, R0, 0, 7); x.clip();
      x.fillStyle = "#F4F7FC"; x.fillRect(CX - R0, CY - R0, R0 * 2, R0 * 2);
      x.fillStyle = "#E6EDF8"; x.beginPath(); x.ellipse(CX, CY + R0 - 14, R0 + 10, 32, 0, 0, 7); x.fill();
      const swirl = 1 - P(t, 0, 3.4);
      LAY.forEach((L, li) => {
        x.fillStyle = L.col; x.strokeStyle = L.col;
        for (let i = 0; i < L.n * .7; i++) {
          const id = i + li * 50, a = R(id) * 6.28 + t * (1.7 * swirl + .05) * (R(id + 2) > .5 ? 1 : -1), rad = R(id + 4) * R0 * .95;
          const fall = (t * L.sp * .5 * (1 - swirl) + R(id + 6) * R0 * 2) % (R0 * 2);
          const X = CX + Math.cos(a) * rad * swirl + (R(id + 8) * 2 - 1) * R0 * .9 * (1 - swirl), Y = CY + Math.sin(a) * rad * swirl + (fall - R0) * (1 - swirl);
          if (L.star) flake(X, Y, L.r[1] * .75, t + id); else { x.beginPath(); x.arc(X, Y, L.r[1] * .9, 0, 7); x.fill(); }
        }
      });
      mac(CY + 46, eio(P(t, 1.1, 1.9)), P(t, 1.9, 2.5), eo(P(t, 2.6, 6)));
      x.restore();
      x.strokeStyle = "#C3CFE6"; x.lineWidth = 2; x.beginPath(); x.arc(CX, CY, R0, 0, 7); x.stroke();
      x.globalAlpha = .65; x.strokeStyle = "#fff"; x.lineWidth = 5; x.beginPath(); x.arc(CX, CY, R0 - 9, 3.6, 4.5); x.stroke();
      x.lineWidth = 2.5; x.beginPath(); x.arc(CX, CY, R0 - 9, 4.7, 4.85); x.stroke();
      const gl = P(t, 5.4, 6.2);
      if (gl > 0 && gl < 1) { x.globalAlpha = Math.sin(gl * Math.PI) * .8; x.lineWidth = 6; x.beginPath(); x.arc(CX, CY, R0 - 6, -2.2 + gl * 2.6, -1.9 + gl * 2.6); x.stroke(); }
      x.globalAlpha = 1; x.restore();
      // shior
      const a1 = eo(P(t, 3.0, 3.4)), a2 = eo(P(t, 3.15, 3.55));
      x.textAlign = "center";
      if (a1 > 0) { x.globalAlpha = a1; x.fillStyle = INK; x.font = F.tag; x.fillText("Ishonchli b/u MacBook.", CX, 505 + 8 * (1 - a1)); }
      if (a2 > 0) { x.globalAlpha = a2; x.fillStyle = SUB; x.font = F.sub; x.fillText("3 oy kafolat · 8 oygacha bo‘lib to‘lash", CX, 524 + 6 * (1 - a2)); }
      x.globalAlpha = 1; x.textAlign = "left";
      // chana
      if (su > 0 && su < 1) {
        const [X, Y] = pathAt(su), [X2, Y2] = pathAt(Math.min(1, su + .01));
        x.save(); x.translate(X, Y); x.rotate(Math.atan2(Y2 - Y, X2 - X) * .6); sleigh(t); x.restore();
      }
    }
    resize();
    return {seek, resize};
  }
  window.MPIntro = {loadFonts, create, T_END, SHORT_START: 1.0, WHITE: true};
})();
