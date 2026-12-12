# 多語系翻譯：從 Karabiner 繁中化到多系統共用翻譯檔

> 2026-12-09 · 以 Karabiner-Elements 17.0.0 繁中化的實作為例，延伸到企業內部多個網頁系統共用一份翻譯檔的架構。

## 一句話結論

Karabiner 能在一天內加上繁體中文，是因為它把**所有介面文字抽成一份「key → 語言 → 字串」的 JSON 目錄**，程式只認 key。多個網頁系統要共用翻譯，照抄這個設計即可：**一個翻譯來源 repo → 驗證並編譯 → 發佈一份有版本號的 `localizations.json` → 各系統用同一套查詢規則讀它**。

---

## 一、這次的翻譯是怎麼做到的

### 1. Karabiner 的翻譯架構（翻得動的前提）

| 設計 | 內容 | 為什麼重要 |
|---|---|---|
| 文字與程式分離 | 介面上的字串都寫成 key，例如 `settings.sidebar.item.profiles` | 加新語言不必改程式 |
| 依功能拆檔 | `src/apps/localization/Resources/` 下 22 個 JSON，key 前綴＝檔案路徑 | 多人分工不衝突；測試會檢查前綴 |
| 一個 key 多種語言 | `{"en": "Profiles", "ja": "…", "zh-Hans": "配置方案"}` | 缺翻譯時自動退回 `en` |
| 編譯成單一檔 | 22 個檔合併成 1 個 `localizations.json` | 執行期只讀一個檔 |
| **放在 App 外面** | 安裝在 `/Library/Application Support/org.pqrs/Karabiner-Elements/` | 換翻譯不破壞程式簽章，App 偵測到檔案變更就自動重新載入 |
| 語言自動對應 | 用 macOS 的語言比對：`zh-Hant-TW` → `zh-Hant` | 選「跟隨系統」也能用到新語言 |
| 具名佔位符 | `{count}`、`{name}`，替換一次、不再解析 | 各語言可以調整語序，也不怕注入 |

### 2. 這次的流水線

```text
官方 22 個來源檔（釘 commit）
   │  OpenCC s2twp：簡→繁＋台灣用語
   ▼
用語修正表（約 70 條，長詞優先）＋ 正規式修正
   │  例：配置方案→設定檔、粘滯→暫留、應用→App
   ▼
結構驗證：佔位符／英文識別字／換行數 必須與 zh-Hans 完全一致
   ▼
依官方規則格式化 → 編譯 build/localizations.json
   ▼
sudo install 到外部翻譯檔位置 → 截圖確認（含「跟隨系統」）
```

| 步驟 | 做法 | 產出／結果 |
|---|---|---|
| 1. 取來源 | 從 GitHub 下載 `src/apps/localization`，釘在 commit `e46de93` | 可重現 |
| 2. 機器轉換 | 以既有 `zh-Hans` 為底稿，OpenCC `s2twp` | 1,142 條初稿 |
| 3. 用語修正 | 依序套用替換表；官方名稱直接讀 macOS 27 內建的 `zh_TW` 字串表 | 「完全取用磁碟」「裝置控制和資料取用」「暫留按鍵」皆對齊系統 |
| 4. 驗證 | 每條比對 `{佔位符}`、英文識別字、換行數 | 1,142/1,142 通過 |
| 5. 格式化 | 依官方 `localizations.py` 的規則重寫一份（不執行下載的程式碼） | diff 只有新增行（+1,256／−0） |
| 6. 安裝實測 | 裝到外部翻譯檔位置，App 自動重新載入 | 側邊欄、各頁、Auto 模式皆為繁中 |
| 7. 人工決定 | 4 類有爭議的用語由人決定 | 暫留／App／複雜修改／設定精靈 |

### 3. 三個值得帶走的教訓

1. **官方譯名去讀系統字串表，不要憑印象。** 初稿把 Full Disk Access 譯成「完整磁碟取用權限」，macOS 實際是「完全取用磁碟」；直接讀 `SecurityPrivacyExtension.appex` 的 `Localizable.loctable` 就能查到。
2. **驗證要比對「沒參與轉換」的東西。** 佔位符、英文識別字、換行數在轉換前後本來就該一模一樣，對不上就一定是轉壞了；拿轉換後的字串去驗證轉換規則則是循環論證。
3. **機器轉換只能到八成。** 「應用」該是動詞還是 App、「手柄」該是控制器——這種語意判斷要靠人，所以產生器會輸出一份校對清單（`review.md`）。

---

## 二、多個網頁系統怎麼共用一個翻譯檔

### 1. 整體架構

```text
                ┌────────────── i18n-catalog repo（唯一事實來源）──────────────┐
                │  resources/shared.json         共用：按鈕、訊息、日期          │
                │  resources/expense/*.json      報支系統                       │
                │  resources/approval/*.json     簽核流程                       │
                │  resources/receipt/*.json      ReceiptLocator                 │
                └───────────────┬──────────────────────────────────────────────┘
                                │ CI：驗證 → 編譯 → 產生內容雜湊
                                ▼
            dist/localizations.<hash>.json  ＋  dist/manifest.json（目前版本）
                                │ 發佈到內部靜態伺服器 / CDN（或匯入 DB）
        ┌───────────────────────┼───────────────────────┐
        ▼                       ▼                       ▼
  前端（JS／SPA）         ASP.NET MVC（C#）        WebForms（C#）
  fetch + t(key)          Localizer.T(key)         同一個 Localizer
```

### 2. 四種發佈方式怎麼選

| 方式 | 做法 | 優點 | 缺點 | 適用 |
|---|---|---|---|---|
| **A. 中央 JSON＋版本號**（建議） | CI 產出 `localizations.<hash>.json`，各系統讀 `manifest.json` 取目前版本 | 改翻譯不必重新部署各系統；前後端同一份 | 需一台內部靜態伺服器 | 3 個以上系統、前後端都要翻譯 |
| B. 共用套件 | 打包成 NuGet／npm，各系統引用 | 版本最明確、可離線 | 改一個字要各系統升版部署 | 系統少、翻譯很少變 |
| C. 資料庫翻譯表 | Oracle／SQL Server 一張表，後台可編輯 | 業務單位可自行改字 | 前端仍需匯出 JSON；要做快取 | 需要線上維護翻譯的後台 |
| D. git submodule | 各 repo 掛同一個子模組 | 零基礎建設 | 每個系統要手動更新指標 | 小團隊、過渡期 |

> 建議：**A 為主、C 為輔**——翻譯以 repo 為事實來源，需要讓業務單位改字時，再加一個「DB → 匯出 JSON → 送 PR」的後台流程。

### 3. 共用規則（照 Karabiner 的設計）

| 規則 | 內容 |
|---|---|
| key 命名 | `<系統>.<頁面>.<用途>`，共用的放 `shared.`；**key 前綴必須等於檔案路徑**（CI 檢查） |
| 必填語言 | 每個 key 一定要有 `en`（或你指定的基準語言） |
| 退回順序 | 使用者語言 → `zh-Hant` → `en` → 直接顯示 key（看得到缺什麼，不會空白） |
| 佔位符 | 只用具名 `{name}`；**禁止字串拼接**（各語言語序不同） |
| 替換 | 替換一次，代入值不再解析（避免 `{x}` 被二次展開、`%` 被當格式） |
| 語言代碼 | BCP 47：`zh-Hant`、`zh-Hans`、`en`、`ja`；瀏覽器的 `zh-TW` 對應到 `zh-Hant` |
| 版本 | 檔名帶內容雜湊（可長期快取），`manifest.json` 指向目前版本 |

### 4. 翻譯來源檔格式

`resources/shared.json`：

```json
{
    "shared.action.save": {
        "en": "Save"
        ,"zh-Hant": "儲存"
        ,"zh-Hans": "保存"
    },
    "shared.message.records_found": {
        "en": "{count} records found"
        ,"zh-Hant": "共找到 {count} 筆資料"
    }
}
```

`resources/expense/form.json`（key 前綴 `expense.form.` ＝ 路徑 `expense/form.json`）：

```json
{
    "expense.form.submit_confirm": {
        "en": "Submit expense report {no} for approval?"
        ,"zh-Hant": "確定送出報支單 {no} 進行簽核？"
    }
}
```

> 逗號放在行首是 Karabiner 的慣例：新增一種語言只多一行，diff 乾淨、合併不衝突。

### 5. 編譯與驗證腳本（Python，CI 直接跑）

`build_catalog.py`：

```python
#!/usr/bin/env python3
"""合併 resources/**/*.json → dist/localizations.<hash>.json＋manifest.json，任何錯誤即 exit 1。"""
import hashlib, json, pathlib, re, sys

ROOT = pathlib.Path(__file__).resolve().parent
SRC, DIST = ROOT / "resources", ROOT / "dist"
BASE_LANG = "en"
LANG_TAG = re.compile(r"[a-z]{2,8}(?:-[A-Za-z0-9]{1,8})*")
PLACEHOLDER = re.compile(r"\{([A-Za-z][A-Za-z0-9_]*)\}")


def no_dup(pairs):
    seen = {}
    for k, v in pairs:
        if k in seen:
            raise ValueError(f"重複的 key：{k}")
        seen[k] = v
    return seen


def main() -> int:
    catalog, owner, errors = {}, {}, []
    for path in sorted(SRC.rglob("*.json")):
        rel = path.relative_to(SRC).with_suffix("")
        prefix = ".".join(rel.parts) + "."
        data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=no_dup)
        for key, tr in data.items():
            where = f"{path.relative_to(ROOT)}: {key}"
            if not key.startswith(prefix):
                errors.append(f"{where} 必須以 {prefix} 開頭")
            if key in owner:
                errors.append(f"{where} 已定義於 {owner[key]}")
            owner[key] = path.name
            if BASE_LANG not in tr:
                errors.append(f"{where} 缺基準語言 {BASE_LANG}")
                continue
            base_ph = sorted(PLACEHOLDER.findall(tr[BASE_LANG]))
            for lang, text in tr.items():
                if not LANG_TAG.fullmatch(lang) or not isinstance(text, str):
                    errors.append(f"{where} 語言 {lang!r} 不合法")
                elif sorted(PLACEHOLDER.findall(text)) != base_ph:
                    errors.append(f"{where} [{lang}] 佔位符與 {BASE_LANG} 不一致")
            catalog[key] = dict(sorted(tr.items(), key=lambda kv: (kv[0] != BASE_LANG, kv[0])))

    if errors:
        print("❌ 驗證失敗：", *errors, sep="\n  ")
        return 1

    body = json.dumps(dict(sorted(catalog.items())), ensure_ascii=False, indent=2) + "\n"
    digest = hashlib.sha256(body.encode()).hexdigest()[:12]
    DIST.mkdir(exist_ok=True)
    (DIST / f"localizations.{digest}.json").write_text(body, encoding="utf-8")
    (DIST / "localizations.json").write_text(body, encoding="utf-8")  # 給後端讀固定路徑
    langs = sorted({l for tr in catalog.values() for l in tr})
    coverage = {l: sum(l in tr for tr in catalog.values()) for l in langs}
    (DIST / "manifest.json").write_text(json.dumps(
        {"version": digest, "file": f"localizations.{digest}.json",
         "keys": len(catalog), "coverage": coverage}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    print(f"✅ {len(catalog)} 個 key，版本 {digest}，覆蓋率 {coverage}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

### 6. 前端（純 JS，任何框架都能包）

`i18n.js`：

```js
// 與 Karabiner 相同的查詢規則：語言比對 → 退回鏈 → 具名佔位符只替換一次
const PLACEHOLDER = /\{([A-Za-z][A-Za-z0-9_]*)\}/g;

export function resolveLanguage(available, preferred = navigator.languages) {
  const alias = { "zh-TW": "zh-Hant", "zh-HK": "zh-Hant", "zh-MO": "zh-Hant",
                  "zh-CN": "zh-Hans", "zh-SG": "zh-Hans" };
  for (const raw of preferred) {
    const tag = alias[raw] ?? raw;
    const hit = available.find(l => tag === l || tag.startsWith(l + "-"));
    if (hit) return hit;
  }
  return available.includes("zh-Hant") ? "zh-Hant" : "en";
}

export async function createI18n({ baseUrl, lang, fallback = ["zh-Hant", "en"] }) {
  const manifest = await (await fetch(`${baseUrl}/manifest.json`, { cache: "no-cache" })).json();
  const catalog = await (await fetch(`${baseUrl}/${manifest.file}`)).json(); // 檔名含雜湊，可長期快取
  const languages = [...new Set(Object.values(catalog).flatMap(Object.keys))].sort();
  const current = lang ?? resolveLanguage(languages);
  const chain = [current, ...fallback.filter(l => l !== current)];

  function t(key, args = {}) {
    const tr = catalog[key];
    if (!tr) return key;                                 // 缺 key：顯示 key，一眼看出漏了什麼
    const found = chain.find(l => tr[l] != null);
    const template = found ? tr[found] : key;
    return template.replace(PLACEHOLDER, (m, name) =>    // 只替換一次，代入值不再解析
      Object.prototype.hasOwnProperty.call(args, name) ? String(args[name]) : m);
  }
  return { t, lang: current, languages, version: manifest.version };
}
```

使用：

```html
<script type="module">
  import { createI18n } from "/static/i18n.js";
  const i18n = await createI18n({ baseUrl: "https://i18n.intra.example/catalog" });
  document.querySelectorAll("[data-i18n]").forEach(el => { el.textContent = i18n.t(el.dataset.i18n); });
  console.log(i18n.t("shared.message.records_found", { count: 42 })); // 共找到 42 筆資料
</script>
<button data-i18n="shared.action.save"></button>
```

### 7. 後端（C#，MVC 與 WebForms 共用）

`Localizer.cs`（.NET Framework 4.x 與 .NET 6+ 皆可，用 Newtonsoft.Json）：

```csharp
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;
using System.Threading;
using Newtonsoft.Json;

public sealed class Localizer : IDisposable
{
    private static readonly Regex Placeholder = new Regex(@"\{([A-Za-z][A-Za-z0-9_]*)\}", RegexOptions.Compiled);
    private readonly string _path;
    private readonly string[] _fallback;
    private readonly FileSystemWatcher _watcher;
    private Dictionary<string, Dictionary<string, string>> _catalog;

    public Localizer(string path, params string[] fallback)
    {
        _path = path;
        _fallback = fallback.Length > 0 ? fallback : new[] { "zh-Hant", "en" };
        Reload();
        _watcher = new FileSystemWatcher(Path.GetDirectoryName(path), Path.GetFileName(path))
        { NotifyFilter = NotifyFilters.LastWrite | NotifyFilters.FileName, EnableRaisingEvents = true };
        _watcher.Changed += (s, e) => SafeReload();
        _watcher.Created += (s, e) => SafeReload();
        _watcher.Renamed += (s, e) => SafeReload();
    }

    public IReadOnlyCollection<string> Languages =>
        Volatile.Read(ref _catalog).Values.SelectMany(t => t.Keys).Distinct().OrderBy(l => l).ToList();

    public string T(string key, string lang, IDictionary<string, object> args = null)
    {
        var catalog = Volatile.Read(ref _catalog);
        if (!catalog.TryGetValue(key, out var tr)) return key;
        string template = null;
        foreach (var l in new[] { lang }.Concat(_fallback))
            if (l != null && tr.TryGetValue(l, out template)) break;
        if (template == null) return key;
        if (args == null || args.Count == 0) return template;
        return Placeholder.Replace(template, m =>
            args.TryGetValue(m.Groups[1].Value, out var v) ? Convert.ToString(v) : m.Value);
    }

    private void Reload()
    {
        var json = File.ReadAllText(_path);
        var parsed = JsonConvert.DeserializeObject<Dictionary<string, Dictionary<string, string>>>(json);
        if (parsed == null || parsed.Count == 0) throw new InvalidDataException("翻譯檔是空的");
        Volatile.Write(ref _catalog, parsed);          // 整份替換，讀取端不加鎖
    }

    private void SafeReload()
    {
        for (var i = 0; i < 5; i++)
        {
            try { Thread.Sleep(200); Reload(); return; }
            catch (IOException) { }                        // 檔案還在寫入，稍後重試
            catch (JsonException) { return; }              // 壞檔：保留舊版，不讓網站掛掉
            catch (InvalidDataException) { return; }
        }
    }

    public void Dispose() => _watcher.Dispose();
}
```

註冊與使用：

```csharp
// MVC：Global.asax 或 Startup
public static class I18n
{
    public static readonly Localizer Current =
        new Localizer(@"D:\shared\i18n\localizations.json", "zh-Hant", "en");
}

// Controller / Razor
ViewBag.Title = I18n.Current.T("expense.form.title", "zh-Hant");
@I18n.Current.T("shared.message.records_found", "zh-Hant", new Dictionary<string, object> { ["count"] = Model.Count })

// WebForms code-behind
btnSave.Text = I18n.Current.T("shared.action.save", (string)Session["Lang"] ?? "zh-Hant");
```

> 後端讀**固定路徑**的 `localizations.json`（部署時由 CI 覆寫），前端讀**帶雜湊**的檔名——同一份內容，兩種快取策略。

### 8. 需要線上編輯時：資料庫翻譯表

Oracle：

```sql
CREATE TABLE I18N_TEXT (
    TEXT_KEY    VARCHAR2(200)   NOT NULL,
    LANG        VARCHAR2(16)    NOT NULL,
    TEXT        NVARCHAR2(2000) NOT NULL,
    UPDATED_BY  VARCHAR2(50),
    UPDATED_AT  DATE DEFAULT SYSDATE NOT NULL,
    CONSTRAINT PK_I18N_TEXT PRIMARY KEY (TEXT_KEY, LANG)
);
```

SQL Server：

```sql
CREATE TABLE dbo.I18N_TEXT (
    TEXT_KEY    VARCHAR(200)   NOT NULL,
    LANG        VARCHAR(16)    NOT NULL,
    TEXT        NVARCHAR(2000) NOT NULL,
    UPDATED_BY  VARCHAR(50)    NULL,
    UPDATED_AT  DATETIME2      NOT NULL CONSTRAINT DF_I18N_TEXT_UPDATED DEFAULT SYSDATETIME(),
    CONSTRAINT PK_I18N_TEXT PRIMARY KEY (TEXT_KEY, LANG)
);

-- 找出缺繁中的 key（以 en 為基準）
SELECT e.TEXT_KEY
FROM dbo.I18N_TEXT e
WHERE e.LANG = 'en'
  AND NOT EXISTS (SELECT 1 FROM dbo.I18N_TEXT t WHERE t.TEXT_KEY = e.TEXT_KEY AND t.LANG = 'zh-Hant');
```

> DB 改完不要讓各系統直接查表：每晚（或按一下「發佈」）把表匯出成 `resources/*.json` 送 PR，走同一套 CI 驗證，**事實來源仍只有一個**。

### 9. 導入步驟（逐步迭代）

| # | 步驟 | 完成標準 |
|---|---|---|
| 1 | 建 `i18n-catalog` repo，先只放 `shared.json`（按鈕、通用訊息） | CI 跑 `build_catalog.py` 通過 |
| 2 | 選一個系統（建議報支系統）把寫死的字串改成 `T(key)` | 畫面與原本一字不差 |
| 3 | 發佈 `dist/` 到內部靜態伺服器，後端改讀共用路徑 | 改翻譯不需重新部署系統 |
| 4 | 第二個系統接入，共用 `shared.*` | 兩系統按鈕用語一致 |
| 5 | 加入第二語言（例如 `en` 或 `vi`） | 覆蓋率報表 ≥ 95% |
| 6 | （選用）DB 後台 → 匯出 → PR | 業務單位能自行改字 |

### 10. 常見地雷

| 地雷 | 症狀 | 對策 |
|---|---|---|
| 字串拼接 `"共" + n + "筆"` | 換語言後語序錯亂 | 一律 `{count}` 佔位符 |
| 同一句話各系統各寫一份 | 「儲存」「存檔」「保存」並存 | 先查 `shared.*` 再新增 |
| 缺翻譯回傳空字串 | 畫面一片空白、沒人發現 | 退回到 `en`，最後顯示 key |
| 前端快取舊翻譯 | 改了字使用者看不到 | 檔名帶雜湊＋`manifest.json` 不快取 |
| 壞掉的 JSON 上線 | 全站文字變 key | CI 驗證擋下；後端重載失敗時保留舊版 |
| 機器翻譯直接上線 | 「應用」被譯錯語意 | 產出校對清單，有爭議的用語由人決定 |

---

## 參考

- Karabiner-Elements 翻譯來源：<https://github.com/pqrs-org/Karabiner-Elements/tree/main/src/apps/localization>
- 本次產生器：`jimmy_scripts/karabiner_zh_hant/build_zh_hant.py`
- BCP 47 語言標籤：<https://www.w3.org/International/articles/language-tags/>
