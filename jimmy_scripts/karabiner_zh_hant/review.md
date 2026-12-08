# Karabiner-Elements 繁中初稿校對清單

- 來源 commit：`e46de9369a9b975767913d37c86e5988c1140a1e`
- 字串總數：1142，已轉繁中：1142
- 驗證：佔位符、英文識別字、換行數皆與 zh-Hans 一致

## App（41 條）

原為「應用」，統一改成 App，請確認語句通順

| key | English | 繁中初稿 |
| --- | --- | --- |
| `event_viewer.frontmost.bundle_identifier` | Bundle Identifier:  | App 識別碼（Bundle Identifier）： |
| `event_viewer.frontmost.hint` | Switch to the app whose bundle identifier you want to check. | 切換到目標 App，即可檢視它的 App 識別碼。 |
| `event_viewer.macos_key_events.description` | Shows the key events macOS sends to apps after Karabiner-Elements applies any remapping. | 顯示經過 Karabiner-Elements 重新對應後，macOS 傳送給 App 的鍵盤事件。 |
| `event_viewer.secure_input.cannot_capture` | Secure Keyboard Entry is enabled in another application (for example, when a password field is open). EventViewer cannot | 其他 App 已啟用「安全鍵盤輸入」（例如正在顯示密碼輸入框）。 此保護啟用期間，事件檢視器無法擷取輸入事件。 |
| `event_viewer.secure_input.title` | Secure Keyboard Entry is enabled in another application | 其他 App 已啟用「安全鍵盤輸入」 |
| `event_viewer.sidebar.frontmost_application` | Frontmost App History | 前景 App 歷史 |
| `multitouch_extension.action.restart` | Restart app | 重新啟動 App |
| `multitouch_extension.advanced.relaunch` | Relaunch after wake from sleep | 從睡眠喚醒後自動重新啟動本 App |
| `multitouch_extension.advanced.relaunch_wait` | Wait before relaunch: | App 重新啟動前等待時間： |
| `multitouch_extension.power.display_sleep` | Keep user-interactive activity running while the display sleeps | 顯示器睡眠時仍保持 App 活躍 |
| `multitouch_extension.power.enable` | Enable user-interactive activity for better responsiveness to user input | 保持 App 活躍，提高輸入回應速度 |
| `settings.debug.preview_hint` | Alerts use the current app language and sample states. Click anywhere in the preview or press Escape to close it. Previe | 提示預覽會使用目前 App 語言和範例狀態。按一下預覽中的任意位置，或按 Esc 鍵即可關閉。預覽中的操作不會變更設定。 開啟預覽後會顯示勾選標記，方便識別已檢視的預覽。 |
| `settings.expert.accessibility_monitoring.frontmost_application_description` | Uses system-wide Accessibility information to detect system overlays such as Spotlight that ordinary application-switch  | 使用系統範圍的輔助使用資訊來偵測 Spotlight 等可能不會顯示為普通 App 切換的系統疊加層。 |
| `settings.key_picker.consumer_key_code.ac_desktop_show_all_applications` | ac_desktop_show_all_applications | 顯示所有 App（ac_desktop_show_all_applications） |
| `settings.key_picker.consumer_key_code.al_Calendar_Or_Schedule` | al_Calendar_Or_Schedule | 開啟日曆或日程 App（al_Calendar_Or_Schedule） |
| `settings.key_picker.consumer_key_code.al_a_or_v_capture_or_playback` | al_a_or_v_capture_or_playback | 開啟影音擷取或播放 App（al_a_or_v_capture_or_playback） |
| `settings.key_picker.consumer_key_code.al_alarms` | al_alarms | 開啟鬧鐘 App（al_alarms） |
| `settings.key_picker.consumer_key_code.al_checkbook_or_finance` | al_checkbook_or_finance | 開啟支票簿或財務 App（al_checkbook_or_finance） |
| `settings.key_picker.consumer_key_code.al_clock` | al_clock | 開啟時鐘 App（al_clock） |
| `settings.key_picker.consumer_key_code.al_database_app` | al_database_app | 開啟資料庫 App（al_database_app） |
| `settings.key_picker.consumer_key_code.al_email_reader` | al_email_reader (Mail) | 開啟郵件 App（al_email_reader，郵件 Mail） |
| `settings.key_picker.consumer_key_code.al_instant_messaging` | al_instant_messaging | 開啟即時通訊 App（al_instant_messaging） |
| `settings.key_picker.consumer_key_code.al_log_or_journal_or_timecard` | al_log_or_journal_or_timecard | 開啟記錄、日記或工時記錄 App（al_log_or_journal_or_timecard） |
| `settings.key_picker.consumer_key_code.al_navigation` | al_navigation | 開啟導航 App（al_navigation） |
| `settings.key_picker.consumer_key_code.al_network_chat` | al_network_chat | 開啟網路聊天 App（al_network_chat） |
| `settings.key_picker.consumer_key_code.al_network_conference` | al_network_conference | 開啟網路會議 App（al_network_conference） |
| `settings.key_picker.consumer_key_code.al_next_task_or_application` | al_next_task_or_application | 切換到下一個任務或 App（al_next_task_or_application） |
| `settings.key_picker.consumer_key_code.al_preemptive_halt_task_or_application` | al_preemptive_halt_task_or_application | 強制停止任務或 App（al_preemptive_halt_task_or_application） |
| `settings.key_picker.consumer_key_code.al_presentation_app` | al_presentation_app (Keynote) | 開啟簡報 App（al_presentation_app，Keynote 講演） |
| `settings.key_picker.consumer_key_code.al_previous_task_or_application` | al_previous_task_or_application | 切換到上一個任務或 App（al_previous_task_or_application） |
| `settings.key_picker.consumer_key_code.al_select_task_or_application` | al_select_task_or_application | 選擇任務或 App（al_select_task_or_application） |
| `settings.key_picker.consumer_key_code.al_spreadsheet` | al_spreadsheet (Numbers) | 開啟電子表格 App（al_spreadsheet，Numbers 表格） |
| `settings.key_picker.consumer_key_code.al_task_or_project_manager` | al_task_or_project_manager | 開啟任務或專案管理 App（al_task_or_project_manager） |
| `settings.key_picker.consumer_key_code.al_telephony_or_dialer` | al_telephony_or_dialer | 開啟電話或撥號 App（al_telephony_or_dialer） |
| `settings.key_picker.consumer_key_code.al_virus_protection` | al_virus_protection | 開啟病毒防護 App（al_virus_protection） |
| `settings.key_picker.consumer_key_code.al_word_processor` | al_word_processor (Pages) | 開啟文書處理 App（al_word_processor，Pages 文稿） |
| `settings.key_picker.generic_desktop.system_app_menu` | system_app_menu | 系統 App 選單（system_app_menu） |
| `settings.key_picker.gui` | Generic GUI application control keys | 通用 App 控制鍵（GUI） |
| `settings.key_picker.key_code.application` | application | App 選單鍵（application） |
| `settings.key_picker.launch` | Application launch keys | App 啟動鍵 |
| `settings.ui.notification_window_show_icon` | Show application icon | 顯示 App 圖示 |

## 複雜修改（5 條）

Complex Modifications；另一譯法「進階修改」

| key | English | 繁中初稿 |
| --- | --- | --- |
| `settings.changed_settings.section.complex_modifications` | Complex Modifications | 複雜修改 |
| `settings.changed_settings.setting.rules_count` | Complex Modifications rule count | 複雜修改規則數量 |
| `settings.complex_modifications.editor.rules_changed` | The editor was closed because the selected profile or Complex Modifications rules changed. | 由於目前選中的設定檔或複雜修改規則已變更，編輯器已關閉。 |
| `settings.sidebar.item.complex_modifications` | Complex Modifications | 複雜修改 |
| `settings.ui.notification_description` | What is the notification window?  The notification window displays the status of sticky modifiers and messages from Comp | 什麼是通知視窗？  通知視窗會顯示相黏修飾鍵的狀態，以及「複雜修改」發出的訊息。 |

## 指令碼（2 條）

script；台灣也常用「腳本」

| key | English | 繁中初稿 |
| --- | --- | --- |
| `settings.complex_modifications.editor.new_script_hint` | Edit the script content and press the Save button. | 編輯指令碼內容後按一下「儲存」按鈕。 |
| `settings.complex_modifications.editor.result` | Script execution result | 指令碼執行結果 |

## 設定精靈（2 條）

Setup；macOS 繁中也常用「設定輔助程式」

| key | English | 繁中初稿 |
| --- | --- | --- |
| `settings.debug.category.setup` | Setup | 設定精靈 |
| `settings.sidebar.item.setup` | Setup | 設定精靈 |

## 相黏（21 條）

Sticky；macOS 繁中輔助使用稱「相黏鍵」

| key | English | 繁中初稿 |
| --- | --- | --- |
| `settings.key_picker.sticky` | Sticky modifier keys | 相黏修飾鍵 |
| `settings.key_picker.sticky_fn` | sticky fn | 相黏 Fn 鍵 |
| `settings.key_picker.sticky_fn_no_hold` | sticky fn (pressing and holding down is disabled) | 相黏 Fn 鍵（不支援按住操作） |
| `settings.key_picker.sticky_left_command` | sticky left_command | 相黏左 Command 鍵 |
| `settings.key_picker.sticky_left_command_no_hold` | sticky left_command (pressing and holding down is disabled) | 相黏左 Command 鍵（不支援按住操作） |
| `settings.key_picker.sticky_left_control` | sticky left_control | 相黏左 Control 鍵 |
| `settings.key_picker.sticky_left_control_no_hold` | sticky left_control (pressing and holding down is disabled) | 相黏左 Control 鍵（不支援按住操作） |
| `settings.key_picker.sticky_left_option` | sticky left_option | 相黏左 Option 鍵 |
| `settings.key_picker.sticky_left_option_no_hold` | sticky left_option (pressing and holding down is disabled) | 相黏左 Option 鍵（不支援按住操作） |
| `settings.key_picker.sticky_left_shift` | sticky left_shift | 相黏左 Shift 鍵 |
| `settings.key_picker.sticky_left_shift_no_hold` | sticky left_shift (pressing and holding down is disabled) | 相黏左 Shift 鍵（不支援按住操作） |
| `settings.key_picker.sticky_right_command` | sticky right_command | 相黏右 Command 鍵 |
| `settings.key_picker.sticky_right_command_no_hold` | sticky right_command (pressing and holding down is disabled) | 相黏右 Command 鍵（不支援按住操作） |
| `settings.key_picker.sticky_right_control` | sticky right_control | 相黏右 Control 鍵 |
| `settings.key_picker.sticky_right_control_no_hold` | sticky right_control (pressing and holding down is disabled) | 相黏右 Control 鍵（不支援按住操作） |
| `settings.key_picker.sticky_right_option` | sticky right_option | 相黏右 Option 鍵 |
| `settings.key_picker.sticky_right_option_no_hold` | sticky right_option (pressing and holding down is disabled) | 相黏右 Option 鍵（不支援按住操作） |
| `settings.key_picker.sticky_right_shift` | sticky right_shift | 相黏右 Shift 鍵 |
| `settings.key_picker.sticky_right_shift_no_hold` | sticky right_shift (pressing and holding down is disabled) | 相黏右 Shift 鍵（不支援按住操作） |
| `settings.ui.indicate_sticky_modifier_keys_state` | Indicate sticky modifier key state | 顯示相黏修飾鍵狀態 |
| `settings.ui.notification_description` | What is the notification window?  The notification window displays the status of sticky modifiers and messages from Comp | 什麼是通知視窗？  通知視窗會顯示相黏修飾鍵的狀態，以及「複雜修改」發出的訊息。 |

## 裝置控制與資料取用（6 條）

macOS 27 新權限，繁中官方名稱未確認

| key | English | 繁中初稿 |
| --- | --- | --- |
| `settings.setup.completed.input_monitoring_macos27` | Input event capture is allowed. (It may be granted via Device Control and Data Access permission.) | 已允許擷取輸入事件。 （該權限也可能透過「裝置控制與資料取用」權限間接授予。） |
| `settings.setup.device_control_and_data_access.description` | Karabiner-Core-Service requires device control and data access. Please allow it in System Settings > Privacy & Security  | Karabiner-Core-Service 需要控制裝置和取用資料。 請在「系統設定」 > 「隱私權與安全性」 > 「裝置控制與資料取用」中允許。 |
| `settings.setup.device_control_and_data_access_required` | Please configure Device Control and Data Access first | 請先設定「裝置控制與資料取用」 |
| `settings.setup.item.device_control_and_data_access` | Device Control and Data Access | 裝置控制與資料取用 |
| `settings.setup.open_device_control_and_data_access` | Go to Device Control and Data Access Setup | 前往「裝置控制與資料取用」設定 |
| `settings.setup.system_settings.open_device_control_and_data_access` | Open Device Control and Data Access Settings… | 開啟「裝置控制與資料取用」設定… |
