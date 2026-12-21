// 0050 ＋ 00631L 即時市價：TWSE MIS 即時報價（免金鑰）。台股慣例紅漲綠跌。
// 盤中主欄位 z 有時是 "-"，最新成交價在 trade.z（2026-12-21 實測）。
const STOCKS = [{ code: "0050", name: "元大台灣50" }, { code: "00631L", name: "元大台灣50正2" }];
const URL = "https://mis.twse.com.tw/stock/api/getStockInfo.jsp?ex_ch=" + STOCKS.map(s => "tse_" + s.code + ".tw").join("|");
const FULL = { maxWidth: "infinity", maxHeight: "infinity" };
const system = ({ ground = { light: "#FFFFFF", dark: "#1F1F1F" }, well = { light: "#F4F4F4", dark: "#2C2C2C" }, ink = { light: "#1A1A1A", dark: "#EFEFEF" }, gray = { light: "#1A1A1AB3", dark: "#EFEFEFB3" }, accent = ink, muted = { light: "#1A1A1A9E", dark: "#EFEFEF8C" } } = {}) => {
  const t = (s, font, weight, o = {}) => Text(String(s), { font, weight, color: ink, lineLimit: 1, ...o });
  return { ground, well, ink, gray, accent, muted, t, second: (s, font = 15, o = {}) => t(s, font, "regular", { color: gray, ...o }),
    root: { containerBackground: { linear: [ground, ground] }, tint: accent, color: ink, lineGap: 3, padding: 4, ...FULL } }; };
const UP = "#FF6B6B", DOWN = "#3DD68C", FLAT = "#FFFFFFD9";
const { t, second, root } = system({ ground: "#121519", well: "#1E232A", ink: "#FFFFFF", gray: "#FFFFFFB3", muted: "#FFFFFF8C", accent: UP });
const LEFT = { maxWidth: "infinity", frameAlign: "leading" };

const num = s => { const v = parseFloat(s); return isFinite(v) && v > 0 ? v : null; };
const f2 = v => (v == null ? "—" : v.toFixed(2));
const tpe = now => { const p = {}; for (const { type, value } of new Intl.DateTimeFormat("en-US", { timeZone: "Asia/Taipei", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).formatToParts(new Date(now))) p[type] = value;
  return { ymd: p.year + p.month + p.day, min: +p.hour * 60 + +p.minute }; };
const quoteOf = (ctx, code) => ctx.state.qs?.[code] ?? (code === "0050" ? ctx.state.q : null);

// 一檔的報價狀態：價格、漲跌、說明字
const view = (ctx, s) => { const q = quoteOf(ctx, s.code); if (!q) return null;
  const live = q.price != null, price = live ? q.price : q.prev, diff = live ? Math.round((q.price - q.prev) * 100) / 100 : 0;
  const pct = q.prev ? diff / q.prev * 100 : 0, color = diff > 0 ? UP : diff < 0 ? DOWN : FLAT;
  const now = tpe(ctx.now), today = q.date === now.ymd;
  const note = !today ? q.date.slice(4, 6).replace(/^0/, "") + "/" + q.date.slice(6) + " 收盤"
    : !live ? (now.min >= 540 && now.min < 810 ? "尚未成交 · 昨收" : "尚未開盤 · 昨收") : now.min < 810 && q.time < "13:30" ? "盤中 " + q.time : "今日收盤";
  return { ...s, ...q, live, price, diff, pct, color, note }; };
const views = ctx => STOCKS.map(s => view(ctx, s)).filter(Boolean);

const sign = x => (x > 0 ? "+" : "");
const arrow = v => Icon(v.diff > 0 ? "caret-up" : v.diff < 0 ? "caret-down" : "minus", { label: v.code + (v.diff > 0 ? " 漲" : v.diff < 0 ? " 跌" : " 平盤"), font: 17, style: "fill", color: v.color });
const change = (v, font = 15, o = {}) => HStack({ spacing: 4, hidden: !v.live, ...o },
  t(sign(v.diff) + v.diff.toFixed(2) + "  " + sign(v.pct) + v.pct.toFixed(2) + "%", font, "semibold", { color: v.color, monospacedDigit: true, fixedSize: true }), arrow(v));
const pctText = (v, font = 13, o = {}) => t(v.live ? sign(v.pct) + v.pct.toFixed(2) + "%" : "昨收", font, "semibold", { color: v.live ? v.color : "#FFFFFFB3", monospacedDigit: true, fixedSize: true, ...o });
const hero = (v, font = 34, o = {}) => t(f2(v.price), font, "bold", { color: v.live ? v.color : "#FFFFFF", contentTransition: "numericText", accentable: true, ...o });
const tag = v => t(v.code, 15, "bold", { color: "#121519", background: "#FFFFFF", cornerRadius: 8, height: 28, padding: { horizontal: 8 }, fixedSize: true });
const again = side => Button({ action: "refresh" }, Icon("arrow-clockwise", { label: "重新整理", font: 17, style: "bold", color: "#FFFFFFB3", width: 32, height: 32, frameAlign: side }));
const vol = v => (v.vol == null ? "—" : Math.round(v.vol).toLocaleString("zh-TW") + " 張");

// 主圖：跌停 ↔ 漲停 的軌道，昨收是刻度，今天的位置是圓點
const limits = v => [v.low10 ?? v.prev * 0.9, v.high10 ?? v.prev * 1.1];
const track = (v, w) => { const [lo, hi] = limits(v), at = x => 8 + Math.min(Math.max((x - lo) / (hi - lo), 0), 1) * (w - 16);
  const pc = at(v.prev), px = at(v.price);
  return ZStack({ align: "leading", width: w, height: 16, label: v.code + " 今日位置在跌停與漲停之間" },
    Capsule({ fill: "#FFFFFF26", width: w, height: 8 }),
    Capsule({ fill: v.color, width: Math.max(8, Math.abs(px - pc) + 8), height: 8, offset: { x: Math.min(px, pc) - 4 } }),
    Rectangle({ fill: "#FFFFFF", width: 2, height: 16, offset: { x: pc - 1 } }),
    Circle({ fill: v.live ? v.color : "#FFFFFF", width: 14, height: 14, offset: { x: px - 7 } })); };
const band = (v, w) => { const [lo, hi] = limits(v);
  return VStack({ align: "leading", spacing: 6, width: w }, track(v, w),
    HStack({ spacing: 0, width: w }, second("跌停 " + f2(lo), 13, { width: w / 3, frameAlign: "leading" }), second(v.live ? "昨收 " + f2(v.prev) : "昨收", 13, { width: w / 3, frameAlign: "center" }), second("漲停 " + f2(hi), 13, { width: w / 3, frameAlign: "trailing" }))); };

widget = {
  layout: 2,
  initialState: { q: null, qs: {} },
  refreshMinutes: 5,
  async load(ctx) {
    const r = await fetch(URL);
    if (!r.ok) throw new Error("HTTP " + r.status + " for 0050 quote: " + (await r.text()).slice(0, 200));
    const list = (await r.json())?.msgArray ?? [], qs = { ...(ctx.state.qs ?? {}) };
    for (const m of list) { if (!m?.c || !num(m.y)) continue;
      const old = qs[m.c], sameDay = old && old.date === m.d;
      const price = num(m.trade?.z) ?? num(m.z) ?? (sameDay ? old.price : null);
      qs[m.c] = { date: m.d, time: String(m.trade?.t || m.t || "").slice(0, 5), price, prev: num(m.y), open: num(m.o), high: num(m.h), low: num(m.l), vol: num(m.v), high10: num(m.u), low10: num(m.w) }; }
    if (!Object.keys(qs).length) throw new Error("no quotes");
    ctx.state.qs = qs;
  },
  actions: { async refresh(ctx) { await widget.load(ctx); } },
  leftOut: { small: ["refresh"] },
  render(ctx) {
    const f = ctx.family, W = ctx.width, cw = W - 40, col = { ...root, align: "leading", spacing: 0 }, vs = views(ctx);
    if (!vs.length) return VStack({ ...col, align: "center", spacing: 8 }, t("台股即時", 20, "bold"), second(ctx.loadError ? "暫時取不到報價" : "讀取報價中", 15));
    const note = vs[0].note;
    if (f === "small") return VStack({ ...col, spacing: 0 },
      vs.map(v => VStack({ align: "leading", spacing: 0, maxWidth: "infinity" },
        HStack({ spacing: 6, maxWidth: "infinity" }, second(v.code, 13, LEFT), pctText(v)), hero(v, 28))));
    if (f === "medium") { const half = (cw - 16) / 2;
      return VStack(col,
        HStack({ spacing: 8, height: 32, maxWidth: "infinity" }, second(note, 15, LEFT), again("trailing")),
        Spacer({ minLength: 0 }),
        HStack({ spacing: 16, align: "top", maxWidth: "infinity" }, vs.map(v => VStack({ align: "leading", spacing: 4, width: half },
          HStack({ spacing: 6, maxWidth: "infinity" }, tag(v), Spacer({ minLength: 0 }), pctText(v)), hero(v, 28), track(v, half)))));
    }
    const xl = f === "extraLarge";
    const section = v => VStack({ align: "leading", spacing: 8, maxWidth: "infinity" },
      HStack({ spacing: 8, maxWidth: "infinity" }, tag(v), second(v.name, 15, LEFT)),
      HStack({ spacing: 12, align: "center", maxWidth: "infinity" }, hero(v, 34), change(v, 15, { height: 20 }), Spacer({ minLength: 0 })),
      band(v, cw));
    const row = (label, pick) => HStack({ spacing: 8, maxWidth: "infinity", height: 24 }, second(label, 15, LEFT), vs.map(v => t(pick(v), 15, "semibold", { monospacedDigit: true, width: 100, frameAlign: "trailing", minScale: 0.8 })));
    return VStack({ ...col, spacing: 0 },
      HStack({ spacing: 12, height: 32, maxWidth: "infinity" }, t("台股即時", 17, "semibold", { fixedSize: true }), second(note, 15, LEFT), again("trailing")),
      Spacer({ minLength: 12 }),
      VStack({ align: "leading", spacing: 20, maxWidth: "infinity" }, vs.map(section)),
      xl ? Spacer({ minLength: 16 }) : null,
      xl ? VStack({ align: "leading", spacing: 4, maxWidth: "infinity" },
        HStack({ spacing: 8, maxWidth: "infinity", height: 24 }, second("今日", 15, LEFT), vs.map(v => second(v.code, 15, { width: 100, frameAlign: "trailing" }))),
        row("開盤", v => f2(v.open)), row("最高", v => f2(v.high)), row("最低", v => f2(v.low)), row("成交量", vol)) : null);
  },
  lockScreen: {
    circular: ctx => { const v = view(ctx, STOCKS[0]); return VStack({ spacing: 0 }, Text("0050", { font: 13, color: "secondary", lineLimit: 1 }), Text(v ? f2(v.price) : "—", { font: 15, weight: "semibold", lineLimit: 1, minScale: 0.6 })); },
    rectangular: ctx => { const vs = views(ctx), line = v => v.code + " " + f2(v.price) + (v.live ? " " + sign(v.pct) + v.pct.toFixed(2) + "%" : "");
      return VStack({ align: "leading", spacing: 0, maxWidth: "infinity", frameAlign: "leading" },
        Text(vs[0] ? line(vs[0]) : "0050 讀取中", { font: 15, weight: "semibold", lineLimit: 1, minScale: 0.6 }),
        Text(vs[1] ? line(vs[1]) : "00631L —", { font: 15, lineLimit: 1, minScale: 0.6 }),
        Text(vs[0] ? vs[0].note : "", { font: 15, color: "secondary", lineLimit: 1 })); },
    inline: ctx => { const vs = views(ctx), p = v => (v.live ? sign(v.pct) + v.pct.toFixed(1) + "%" : f2(v.price));
      return Text(vs.length > 1 ? "0050 " + p(vs[0]) + " 631L " + p(vs[1]) : "0050 · 00631L", { lineLimit: 1 }); },
  },
  extraWide: ctx => widget.render(ctx),
};
