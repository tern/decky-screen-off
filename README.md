# Screen Off · v1.0.1

Decky Loader 外掛。關閉掌機的內建螢幕背光，讓遊戲或下載繼續執行。按下按鍵或移動搖桿即可喚醒螢幕，並恢復關閉前的亮度。

## 安裝與更新

適用於已安裝 Decky Loader 的 Linux 掌機。外掛透過 Linux 的 `/sys/class/backlight` 控制背光，透過 `/dev/input` 偵測喚醒操作。硬體支援依裝置而異。

**權限提醒**　外掛以 root 身分執行，可讀取輸入裝置並寫入背光設定。安裝前請先檢查程式碼。安裝腳本會要求 sudo 權限，將外掛複製到 `~/homebrew/plugins/decky-screen-off` 並重新啟動 Decky Loader。

在桌面模式開啟終端機，首次安裝請執行

```bash
git clone https://github.com/tern/decky-screen-off.git
cd decky-screen-off
bash install.sh
```

更新時，在原本的專案目錄執行

```bash
git pull --ff-only
bash install.sh
```

## 使用方式

1. 開啟 Decky 選單，選擇 **Screen Off**。
2. 若要用觸控喚醒，先開啟「觸控也可喚醒」。此功能預設關閉。
3. 開啟「關閉螢幕」。外掛會忽略最初約 0.4 秒的輸入，以免立即喚醒。
4. 按下按鍵或移動搖桿，確認亮度恢復。

外掛只控制背光，不會阻止系統自動休眠，也不會攔截遊戲收到的按鍵。首次測試時，建議先確認可透過外接鍵盤或遠端終端機操作裝置。

## 疑難排解

若出現「切換螢幕狀態失敗」，可用以下指令查看 Decky 最近的錯誤。

```bash
journalctl -u plugin_loader.service -n 80 --no-pager
```

若日誌顯示寫入 brightness 時發生 Permission denied，請確認已安裝 v1.0.1，並已重新啟動 Decky Loader。

## 版本紀錄

- **v1.0.1**　修正背光寫入權限不足造成的切換失敗。先寫入亮度再關閉背光電源，並將設定改存於 Decky 外掛設定目錄。
- **v1.0.0**　初版，支援關閉背光、按鍵與搖桿喚醒、選用觸控喚醒及亮度還原。
