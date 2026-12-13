// 連線 K7：按一下就把 Keychron K7 以藍牙連回這台 Mac。
//
// 用法：點「連線 K7.app」；除錯可 open -W "…/連線 K7.app"，結果看 ~/Library/Logs/k7_connect.log
//
// 參數（open -W -n "…/連線 K7.app" --args 參數）：
//   --check     只檢查權限與配對清單、寫進日誌，不動連線
//   --selftest  先主動斷開 K7 再跑一次完整重連（會短暫打不了字）
//
// 兩個設計重點：
// 1. 成功判準是「鍵盤已註冊成輸入裝置（HID）」，不是「藍牙顯示已連線」——後者可能連上卻打不了字。
// 2. K7 斷線後不回應 Mac 的呼叫（2026-12-13 實測 9 次全是 page timeout，bluetoothd 記為 STATUS 704），
//    連線要由鍵盤端發起，所以必須有人按一下鍵盤。
//    ⚠ 因此不可連續外呼：呼叫期間可能擋到鍵盤連進來。改成先安靜等 listenFor 秒，沒連上才外呼 callFor 秒，兩者輪流。
//    （實測：停止外呼後約 1 秒鍵盤就連進來了）
// 裝置以名稱從已配對清單找，藍牙位址刻意不寫進來（本 repo 是 Public）。
import Cocoa
import IOBluetooth
import CoreBluetooth
import IOKit.hid

let deviceName = Bundle.main.object(forInfoDictionaryKey: "K7DeviceName") as? String ?? "Keychron K7"
let timeout: TimeInterval = 60      // 總共嘗試多久
let callFor: TimeInterval = 5       // 每次外呼最多多久（系統預設會連呼 3 次約 16 秒，太久）
let listenFor: TimeInterval = 10    // 外呼之間安靜多久，讓鍵盤自己連進來
let halfOpenLimit: TimeInterval = 6 // 藍牙已連但一直沒有鍵盤輸入，多久後斷開重連

func log(_ s: String) {
    let f = DateFormatter(); f.dateFormat = "yyyy-MM-dd HH:mm:ss"
    let line = "\(f.string(from: Date())) \(s)\n"
    let url = FileManager.default.homeDirectoryForCurrentUser
        .appendingPathComponent("Library/Logs/k7_connect.log")
    if let h = try? FileHandle(forWritingTo: url) {
        h.seekToEndOfFile(); h.write(line.data(using: .utf8)!); try? h.close()
    } else {
        try? line.write(to: url, atomically: true, encoding: .utf8)
    }
}

/// 鍵盤是否已註冊成藍牙 HID 裝置（＝真的能打字）。只查註冊表、不開啟裝置，不需要「輸入監控」權限。
func hidReady() -> Bool {
    let m = IOServiceMatching(kIOHIDDeviceKey) as NSMutableDictionary
    m[kIOHIDProductKey] = deviceName
    var it: io_iterator_t = 0
    guard IOServiceGetMatchingServices(kIOMainPortDefault, m, &it) == KERN_SUCCESS else { return false }
    defer { IOObjectRelease(it) }
    while case let s = IOIteratorNext(it), s != 0 {
        defer { IOObjectRelease(s) }
        let t = IORegistryEntryCreateCFProperty(s, kIOHIDTransportKey as CFString, kCFAllocatorDefault, 0)?
            .takeRetainedValue() as? String
        if let t = t, t.hasPrefix("Bluetooth") { return true }   // 排除 USB 有線模式
    }
    return false
}

final class App: NSObject, NSApplicationDelegate {
    var panel: NSPanel!
    let label = NSTextField(labelWithString: "")
    let start = Date()
    var device: IOBluetoothDevice?
    var connecting = false
    var nextTry = Date.distantPast
    var callStart = Date.distantPast
    var halfOpenSince: Date?
    var attempts = 0
    var lastStatus: IOReturn = 0
    var timer: Timer?

    func applicationDidFinishLaunching(_ n: Notification) {
        makePanel()
        let args = CommandLine.arguments
        if args.contains("--check") {
            let p = (IOBluetoothDevice.pairedDevices() as? [IOBluetoothDevice]) ?? []
            let d = p.first { $0.name == deviceName }
            // authorization：0 未詢問、1 受限、2 拒絕、3 已允許
            log("檢查：權限 \(CBManager.authorization.rawValue)、配對 \(p.count) 台、找到 K7 \(d != nil)、藍牙已連 \(d?.isConnected() ?? false)、HID \(hidReady())")
            exit(0)
        }
        let selftest = args.contains("--selftest")
        if !selftest && hidReady() { finish("✅ K7 已經連線", ok: true, note: "原本就已連線"); return }
        guard IOBluetoothHostController.default()?.powerState == kBluetoothHCIPowerStateON else {
            finish("❌ 藍牙沒有開啟，或尚未允許本 App 使用藍牙\n系統設定 → 隱私權與安全性 → 藍牙", ok: false, note: "藍牙關閉或無權限"); return
        }
        let paired = (IOBluetoothDevice.pairedDevices() as? [IOBluetoothDevice]) ?? []
        device = paired.first { $0.name == deviceName }
        guard device != nil else {
            finish("❌ 已配對清單裡找不到「\(deviceName)」\n請先到系統設定配對", ok: false, note: "未配對（清單 \(paired.count) 台）"); return
        }
        nextTry = start + listenFor
        if selftest {
            let r = device!.closeConnection()
            let until = Date() + 5
            while hidReady() && Date() < until { RunLoop.current.run(until: Date() + 0.1) }
            log("自測：斷開回傳 0x\(String(UInt32(bitPattern: r), radix: 16))、斷開後 HID \(hidReady())")
        }
        timer = Timer.scheduledTimer(withTimeInterval: 0.25, repeats: true) { [weak self] _ in self?.tick() }
    }

    func tick() {
        guard let d = device else { return }
        let now = Date(), elapsed = now.timeIntervalSince(start)
        if hidReady() {
            finish("✅ K7 已連線", ok: true, note: String(format: "%.1f 秒、嘗試 %d 次", elapsed, attempts)); return
        }
        if elapsed > timeout {
            finish("❌ 連不上 K7\n請確認：電源在 BT 檔、Fn+1/2/3 選到這台 Mac、有電", ok: false,
                   note: String(format: "逾時、嘗試 %d 次、最後狀態 0x%08x", attempts, UInt32(bitPattern: lastStatus))); return
        }
        show("⌨️ 正在連線 K7…\n請按一下 K7 的任意鍵\n沒反應就按 Fn + 1（或 2、3，這台 Mac 的那組）")

        if d.isConnected() {
            // 藍牙已連，等系統把它註冊成鍵盤；等太久視為假連線，斷開重來
            if halfOpenSince == nil { halfOpenSince = now }
            if now.timeIntervalSince(halfOpenSince!) > halfOpenLimit {
                log("藍牙已連但沒有鍵盤輸入，斷開重連")
                d.closeConnection(); halfOpenSince = nil; nextTry = now + listenFor
            }
            return
        }
        halfOpenSince = nil
        if connecting && now.timeIntervalSince(callStart) > callFor {
            d.closeConnection()   // 取消外呼，把無線電讓出來
            connecting = false; nextTry = now + listenFor
        }
        if !connecting && now >= nextTry {
            attempts += 1
            let r = d.openConnection(self)   // 非同步，結果回到 connectionComplete
            if r == kIOReturnSuccess { connecting = true; callStart = now }
            else { lastStatus = r; nextTry = now + listenFor }
        }
    }

    @objc func connectionComplete(_ d: IOBluetoothDevice!, status: IOReturn) {
        connecting = false
        lastStatus = status
        nextTry = Date() + listenFor
    }

    func finish(_ msg: String, ok: Bool, note: String) {
        timer?.invalidate()
        log("\(ok ? "成功" : "失敗")：\(note)")
        show(msg)
        DispatchQueue.main.asyncAfter(deadline: .now() + (ok ? 1.5 : 7)) { exit(ok ? 0 : 1) }
    }

    func makePanel() {
        panel = NSPanel(contentRect: .zero, styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
        panel.level = .statusBar
        panel.isOpaque = false
        panel.backgroundColor = .clear
        panel.ignoresMouseEvents = true
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
        let v = NSVisualEffectView()
        v.material = .hudWindow; v.state = .active
        v.wantsLayer = true; v.layer?.cornerRadius = 18; v.layer?.masksToBounds = true
        label.font = .systemFont(ofSize: 20, weight: .medium)
        label.alignment = .center
        label.maximumNumberOfLines = 0
        v.addSubview(label)
        panel.contentView = v
    }

    func show(_ s: String) {
        if label.stringValue == s && panel.isVisible { return }
        label.stringValue = s
        let t = label.fittingSize
        let size = NSSize(width: max(t.width + 64, 280), height: t.height + 48)
        // 顯示在滑鼠所在的螢幕（多螢幕時才看得到）
        let scr = NSScreen.screens.first { $0.frame.contains(NSEvent.mouseLocation) } ?? NSScreen.main!
        panel.setFrame(NSRect(x: scr.frame.midX - size.width / 2, y: scr.frame.midY - size.height / 2,
                              width: size.width, height: size.height), display: true)
        label.frame = NSRect(x: 0, y: 24, width: size.width, height: t.height)
        panel.orderFrontRegardless()
    }
}

let app = NSApplication.shared
let delegate = App()
app.delegate = delegate
app.setActivationPolicy(.accessory)
app.run()
